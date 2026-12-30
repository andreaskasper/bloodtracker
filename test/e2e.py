#!/usr/bin/env python3
"""End-to-end check against a built binary, using a real BitTorrent client.

    pip install libtorrent prometheus_client
    python3 test/e2e.py build/bloodtracker
"""
import http.client, multiprocessing, os, signal, socket, subprocess, sys, tempfile, time, traceback, urllib.request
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


def swarm_download(url):
    """One client seeds, the other finds it through the tracker at `url` alone and downloads."""
    def count(*key):
        return metrics()[key]

    seeders, completed = ("bloodtracker_peers", "seeder"), ("bloodtracker_announces_total", "completed")
    before = count(*seeders), count(*completed)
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
        while count(*seeders) == before[0] and time.time() < end:
            time.sleep(0.2)
        assert count(*seeders) == before[0] + 1, (before, metrics())
        leecher = lt.session({**base, "listen_interfaces": "127.0.0.1:16882"})
        h = leecher.add_torrent({"ti": info, "save_path": dst})
        end = time.time() + 40
        while not h.status().is_seeding and time.time() < end:
            time.sleep(0.2)
        assert h.status().is_seeding, "download did not finish"
        assert open(os.path.join(dst, "file.bin"), "rb").read() == data
        end = time.time() + 10
        while count(*completed) == before[1] and time.time() < end:
            time.sleep(0.2)
        assert count(*completed) == before[1] + 1


def swarm(url):
    """`swarm_download` in a process of its own: libtorrent keeps UDP connection ids across sessions,
    and those of an earlier tracker are worthless."""
    p = multiprocessing.get_context("fork").Process(target=swarm_download, args=(url,))
    p.start(), p.join()
    assert p.exitcode == 0, f"no download through {url}"


def bound_address():
    """On a machine with several addresses the UDP answer has to come from the one that was asked."""
    with tempfile.TemporaryFile("w+") as log:
        env = {**os.environ, "BT_PORT": str(PORT + 1), "BT_BIND": "127.0.0.2"}
        p = subprocess.Popen([sys.argv[1]], env=env, stderr=log)
        try:
            time.sleep(0.5)
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(3)
            s.sendto((0x41727101980).to_bytes(8, "big") + bytes(7) + b"\x01", ("127.0.0.2", PORT + 1))
            answer, sender = s.recvfrom(100)
            assert len(answer) == 16 and sender[0] == "127.0.0.2", sender
            assert socket.socket().connect_ex(("127.0.0.1", PORT + 1)) != 0
        finally:
            p.kill(), p.wait()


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


class Tracker:
    """A running tracker, checked for a clean exit at the end."""

    def __init__(self, **settings):
        env = {**os.environ, "BT_PORT": str(PORT), "BT_TRUSTED_PROXIES": "127.0.0.0/8", **settings}
        self.log = tempfile.TemporaryFile("w+")
        self.p = subprocess.Popen([sys.argv[1]], env=env, stderr=self.log)

    def __enter__(self):
        for _ in range(50):
            try:
                get("/health")
                return self
            except OSError:
                assert self.p.poll() is None, self.output()
                time.sleep(0.1)
        raise AssertionError("tracker did not start")

    def __exit__(self, kind, *_):
        self.p.send_signal(signal.SIGTERM)
        code = self.p.wait(5)
        if kind is None:
            assert code == 0, self.output()
        else:
            print(self.output())

    def output(self):
        self.log.seek(0)
        return self.log.read()

    def memory_mib(self):
        line = next(l for l in open(f"/proc/{self.p.pid}/status") if l.startswith("VmRSS"))
        return int(line.split()[1]) // 1024


def refuses_bad_settings():
    with tempfile.NamedTemporaryFile("w", suffix=".txt") as f:
        f.write("# ok\nnot a hash\n")
        f.flush()
        for env, word in [({"BT_PORT": "x"}, "BT_PORT"), ({"BT_ALLOWLIST": f.name}, "line 2"),
                          ({"BT_BIND": "127.0.0.1,10.0.0.1"}, "BT_BIND"), ({"BT_BIND": "localhost"}, "BT_BIND"),
                          ({"BT_ALLOWLIST": "a", "BT_BLOCKLIST": "b"}, "BT_BLOCKLIST")]:
            bad = subprocess.run([sys.argv[1]], env={**os.environ, **env}, capture_output=True, text=True, timeout=5)
            assert bad.returncode == 2 and word in bad.stderr, (env, bad)


def access_list():
    """Allows one torrent, then swaps the list while the tracker runs."""
    def hexed(i):
        return f"{i:020d}".encode().hex()

    def reload_and_wait(t, text, expected):
        f.seek(0), f.truncate(), f.write(text), f.flush()
        t.p.send_signal(signal.SIGHUP)
        end = time.time() + 5
        while expected not in t.output() and time.time() < end:
            time.sleep(0.05)
        assert expected in t.output(), t.output()

    with tempfile.NamedTemporaryFile("w+", suffix=".txt") as f:
        f.write(hexed(1) + "\n"), f.flush()
        with Tracker(BT_ALLOWLIST=f.name) as t:
            assert get(announce(1)).startswith(b"d8:complete")
            assert b"not allowed" in get(announce(2))
            reload_and_wait(t, hexed(2) + "  # swapped\n", "1 tracked torrents dropped")
            assert b"not allowed" in get(announce(1))
            assert get(announce(2)).startswith(b"d8:complete")
            reload_and_wait(t, "garbage\n", "keeping the old one")
            assert get(announce(2)).startswith(b"d8:complete")


def ipv6():
    """True unless the machine has no IPv6."""
    try:
        socket.create_connection(("::1", PORT), 2).close()
    except OSError:
        return False
    url = f"http://[::1]:{PORT}"
    for port in (258, 259):
        got = urllib.request.urlopen(url + announce(77, port=port), timeout=5).read()
    assert got.endswith(b"5:peers0:6:peers618:" + bytes(15) + b"\x01\x01\x02e"), got
    swarm = get(f"/scrape?info_hash={77:020d}")
    assert b"10:incompletei2e" in swarm, swarm
    return True


def main():
    refuses_bad_settings()
    print("ok: bad settings stop the start")
    with Tracker() as t:
        swarm(BASE + "/announce")
        print("ok: libtorrent download over HTTP")
        swarm(f"udp://127.0.0.1:{PORT}/announce")
        assert metrics()[("bloodtracker_requests_total", "udp")] >= 4
        print("ok: libtorrent download over UDP")
        get(announce(1, port=80, left=0), {"X-Forwarded-For": "1.2.3.4"})
        assert get(announce(1), {"X-Forwarded-For": "5.6.7.8"}).endswith(b"5:peers6:\x01\x02\x03\x04\x00\x50e")
        print("ok: X-Forwarded-For from a trusted proxy")
        print("ok: IPv6" if ipv6() else "skipped: no IPv6 on this machine")
        hostile_connections()
        print("ok: garbage, oversized, stalled and pipelined requests")
        rate = load()
        m = metrics()
        print(f"ok: load, {rate:.0f} announces/s (limited by this Python client), {t.memory_mib()} MiB")
        time.sleep(2.5)
        assert metrics()[("bloodtracker_connections_open",)] == 0, "connections leaked"
        assert m[("bloodtracker_torrents",)] >= 500
        print("ok: metrics parse, no leaked connections")
    print("ok: clean exit on SIGTERM")
    bound_address()
    print("ok: answers from the address it is bound to")
    access_list()
    print("ok: access list, reloaded while running")
    with Tracker(BT_THREADS="3") as t:
        load()
        time.sleep(1.2)  # Threads publish their counters twice a second.
        m = metrics()
        assert m[("bloodtracker_threads",)] == 3
        assert m[("bloodtracker_announces_total", "update")] == 40_000, m
        assert m[("bloodtracker_peers", "seeder")] + m[("bloodtracker_peers", "leecher")] == 500 * 32
        swarm(f"udp://127.0.0.1:{PORT}/announce")
        print("ok: three threads, one swarm, nothing lost")


try:
    main()
except Exception:
    trace = traceback.format_exc()
    if os.environ.get("GITHUB_ACTIONS"):
        print("::error title=End to end::" + trace.replace("%", "%25").replace("\n", "%0A"))
    sys.exit(trace)
