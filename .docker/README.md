# bloodtracker

**A BitTorrent tracker that puts speed first and stays small.**

HTTP and UDP on one port, IPv4 and IPv6, everything in RAM: two million peers in
33 MB. Written in [Blood](https://blood-lang.org/). The image holds the binary and
libc, nothing else, and is under 4 MB.

[Documentation](https://andreaskasper.github.io/bloodtracker/) ·
[Source](https://github.com/andreaskasper/bloodtracker) ·
[Issues](https://github.com/andreaskasper/bloodtracker/issues)

> **Experimental.** Blood is pre-alpha and its ownership checker has known gaps.

## Start it

```bash
docker run -d --name bloodtracker --network host --ulimit nofile=65536 \
  --read-only --cap-drop ALL --restart unless-stopped \
  andreaskasper/bloodtracker
curl http://localhost:6969/health
```

Host networking keeps the clients' addresses intact, which a tracker lives from.

Then put one or both of these into a torrent, UDP first:

```
udp://tracker.example.com:6969/announce
http://tracker.example.com:6969/announce
```

## Only your own torrents

Without a list, the tracker accepts every torrent that anybody announces. To limit
it, put one `info_hash` per line into a file:

```bash
docker run -d --name bloodtracker --network host \
  -v ./lists:/lists:ro -e BT_ALLOWLIST=/lists/allow.txt \
  andreaskasper/bloodtracker
docker kill -s HUP bloodtracker   # after a change
```

## Common settings

| Variable | Default | Meaning |
| --- | --- | --- |
| `BT_PORT` | `6969` | TCP and UDP port |
| `BT_BIND` | all addresses | One IPv4 and/or IPv6 address. Set it on servers with several. |
| `BT_THREADS` | `1` | Threads that answer requests |
| `BT_ALLOWLIST`, `BT_BLOCKLIST` | — | Files with torrents to track, or not to track |
| `BT_TRUSTED_PROXIES` | — | Proxies whose `X-Forwarded-For` counts |

[All settings](https://andreaskasper.github.io/bloodtracker/docs.html#settings).
Prometheus metrics are at `/metrics` on the same port.

## Tags

`latest`, `0.1` and `0.1.0` style versions, for `linux/amd64` and `linux/arm64`. The
same image is at `ghcr.io/andreaskasper/bloodtracker`.
