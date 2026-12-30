#!/usr/bin/env python3
"""End-to-end check against a built binary, using a real BitTorrent client.

    pip install libtorrent prometheus_client
    python3 test/e2e.py build/bloodtracker
"""
import http.client, os, signal, socket, subprocess, sys, tempfile, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

import libtorrent as lt
from prometheus_client.parser import text_string_to_metric_families

PORT = 16969
BASE = f"http://127.0.0.1:{PORT}"


def get(path, headers={}):
    return urllib.request.urlopen(urllib.request.Request(BASE + path, headers=headers), timeout=5).read()


def metrics():
    out = {}
    for family in text_string_to_metric_families(get("/metrics").decode()):
        for s in family.samples:
            out[(s.name, *s.labels.values())] = s.value
    return out


def announce(i, port=6881, left=1, extra=""):
    return f"/announce?info_hash={i:020d}&peer_id={i:020d}&port={port}&left={left}{extra}"


def swarm_download(url, done):
    """One client seeds, the other finds it through the tracker at `url` alone and downloads."""
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = os.path.join(tmp, "src"), os.path.join(tmp, "dst")
        os.mkdir(src), os.mkdir(dst)
        data = os.urandom(3_000_000)
        open(os.path.join(src, "file.bin"), "wb").write(data)
        fs = lt.file_storage()
        lt.add_files(fs, os.path.join(src, "file.bin"))
        # A hybrid torrent would announce its v1 and v2 hashes separately.
        ct = lt.create_torrent(fs, flags=lt.create_torrent.v1_only)
        ct.add_tracker(url)
        lt.set_piece_hashes(ct, src)
        info = lt.torrent_info(ct.generate())
        base = dict(enable_dht=False, enable_lsd=False, enable_upnp=False, enable_natpmp=False,
                    allow_multiple_connections_per_ip=True)
        seeder = lt.session({**base, "listen_interfaces": "127.0.0.1:16881"})
        seeder.add_torrent({"ti": info, "save_path": src})
        end = time.time() + 20
        while metrics()[("bloodtracker_peers", "seeder")] < done and time.time() < end:
            time.sleep(0.2)
        leecher = lt.session({**base, "listen_interfaces": "127.0.0.1:16882"})
        h = leecher.add_torrent({"ti": info, "save_path": dst})
        end = time.time() + 40
        while not h.status().is_seeding and time.time() < end:
            time.sleep(0.2)
        assert h.status().is_seeding, "download did not finish"
        assert open(os.path.join(dst, "file.bin"), "rb").read() == data
        end = time.time() + 10
        while metrics()[("bloodtracker_announces_total", "completed")] < done and time.time() < end:
            time.sleep(0.2)
        assert metrics()[("bloodtracker_announces_total", "completed")] == done


def hostile_connections():
    s = socket.create_connection(("127.0.0.1", PORT))
    s.sendall(b"\x00\xff garbage\r\n\r\n")
    assert b" 405 " in s.recv(4096)
    s = socket.create_connection(("127.0.0.1", PORT))
    s.sendall(b"GET /" + b"a" * 20000 + b" HTTP/1.1\r\n\r\n")
    try:
        assert b" 431 " in s.recv(4096)
    except ConnectionResetError:
        pass  # Closed before it had read everything we sent.
    half = [socket.create_connection(("127.0.0.1", PORT)) for _ in range(200)]
    for s in half:
        s.sendall(b"GET /ann")
    assert get("/health") == b"ok\n"
    for s in half:
        s.close()
    # Two pipelined requests, sent one byte at a time.
    s = socket.create_connection(("127.0.0.1", PORT))
    for b in b"GET /health HTTP/1.1\r\nHost: x\r\n\r\nGET /health HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n":
        s.sendall(bytes([b]))
    got = b""
    while chunk := s.recv(4096):
        got += chunk
    assert got.count(b"ok\n") == 2


def load(total=40_000, workers=32):
    def work(w):
        c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
        for i in range(total // workers):
            c.request("GET", announce(i % 500, port=1000 + w, left=w % 2))
            assert c.getresponse().read().startswith(b"d8:complete")
        c.close()
    t = time.time()
    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(work, range(workers)))
    return total / (time.time() - t)


def main():
    env = {**os.environ, "BT_PORT": str(PORT), "BT_TRUSTED_PROXIES": "127.0.0.0/8"}
    bad = subprocess.run([sys.argv[1]], env={**env, "BT_PORT": "x"}, capture_output=True, text=True)
    assert bad.returncode == 2 and "BT_PORT" in bad.stderr
    p = subprocess.Popen([sys.argv[1]], env=env)
    try:
        for _ in range(50):
            try:
                get("/health"); break
            except OSError:
                time.sleep(0.1)
        swarm_download(BASE + "/announce", 1)
        print("ok: libtorrent download over HTTP")
        before = metrics()[("bloodtracker_requests_total", "http")]
        swarm_download(f"udp://127.0.0.1:{PORT}/announce", 2)
        assert metrics()[("bloodtracker_requests_total", "udp")] >= 4 and before > 0
        print("ok: libtorrent download over UDP")
        get(announce(1, port=80, left=0), {"X-Forwarded-For": "1.2.3.4"})
        assert get(announce(1), {"X-Forwarded-For": "5.6.7.8"}).endswith(b"5:peers6:\x01\x02\x03\x04\x00\x50e")
        print("ok: X-Forwarded-For from a trusted proxy")
        hostile_connections()
        print("ok: garbage, oversized, stalled and pipelined requests")
        rate = load()
        m = metrics()
        rss = next(l for l in open(f"/proc/{p.pid}/status") if l.startswith("VmRSS")).split()[1]
        print(f"ok: load, {rate:.0f} announces/s (limited by this Python client), RSS {int(rss) // 1024} MiB")
        time.sleep(2.5)
        assert metrics()[("bloodtracker_connections_open",)] == 0, "connections leaked"
        assert m[("bloodtracker_torrents",)] >= 500
        print("ok: metrics parse, no leaked connections")
    finally:
        p.send_signal(signal.SIGTERM)
        assert p.wait(5) == 0
    print("ok: clean exit on SIGTERM")


main()
