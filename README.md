# bloodtracker

A BitTorrent tracker written in [Blood](https://blood-lang.org/) that puts speed
first and stays small: HTTP and UDP on one port, IPv4 and IPv6, everything in
RAM, two million peers in 33 MB.


### Status & Stats

![Last Commit](https://img.shields.io/github/last-commit/andreaskasper/bloodtracker.svg)
![Commit Activity](https://img.shields.io/github/commit-activity/m/andreaskasper/bloodtracker.svg)
[![Issues](https://img.shields.io/github/issues/andreaskasper/bloodtracker.svg)](https://github.com/andreaskasper/bloodtracker/issues)
[![Docker Pulls](https://img.shields.io/docker/pulls/andreaskasper/bloodtracker.svg)](https://hub.docker.com/r/andreaskasper/bloodtracker)
![Repo Size](https://img.shields.io/github/repo-size/andreaskasper/bloodtracker.svg)
[![CI](https://github.com/andreaskasper/bloodtracker/actions/workflows/ci.yml/badge.svg)](https://github.com/andreaskasper/bloodtracker/actions/workflows/ci.yml)
![Stars](https://img.shields.io/github/stars/andreaskasper/bloodtracker.svg?style=social)

---

> **Experimental.** Blood is pre-alpha and its ownership checker has known gaps.
> Run this because it is fun and fast, not where an outage would hurt.

## A tracker is a very small job

A client says "I have this hash, reach me at this port", and wants to hear who
else said so. That is 26 bytes in and 6 bytes per peer out. Everything beyond
that is overhead, and a fast tracker is mostly a matter of leaving it out.

```
┌────────────┐  UDP  announce · scrape   ┌───────────────┐      ┌──────────────┐
│ BitTorrent │ ────────────────────────► │ bloodtracker  │ ───► │ RAM          │
│  clients   │ ◄──────────────────────── │     :6969     │      │ 8 bytes/peer │
└────────────┘  HTTP announce · scrape   └───────────────┘      └──────────────┘
                                                 │ /metrics
                                                 ▼
                                            Prometheus
```

- **Language:** Blood 0.0.28, standard library only, no dependencies
- **Protocols:** HTTP (BEP 3, 7, 23, 48) and UDP (BEP 15) on port `6969`,
  IPv4 and IPv6
- **Access:** open to all, or an allow list or block list that reloads while
  running
- **State:** in memory only; nothing about a peer is written to disk or logged
- **Footprint:** a binary of about 620 KB, 2.6 MB of RAM when idle, an image of
  under 4 MB

## How fast

One thread on a 2.1 GHz Xeon VM, with the load generator on the other one. 20,000
torrents, 50 peers wanted per announce.

| | Requests per second | Tracker's own CPU time | With the kernel's |
| --- | ---: | ---: | ---: |
| UDP announce | 265,000 – 305,000 | 1.3 µs | 3.5 µs |
| HTTP, connection kept open | 125,000 – 165,000 | 1.9 µs | 6.5 µs |
| HTTP, new connection each time | 47,000 – 51,000 | 2.2 µs | 13.5 µs |

The last row is limited by the load generator, not by the tracker. Numbers from
a shared VM move by 20 % between runs; repeat them on your machine with
`test/bench/run.sh build/bloodtracker`. A UDP answer takes about 2,200
instructions from packet to packet, an HTTP answer about 4,400.

More threads help as long as there are free cores. On GitHub's runners with four
cores, two of them busy with generating the load:

| | UDP, 1 thread | UDP, 2 threads | HTTP kept open, 1 | HTTP kept open, 2 |
| --- | ---: | ---: | ---: | ---: |
| ARM (`ubuntu-24.04-arm`) | 348,000 | 629,000 | 188,000 | 380,000 |
| AMD EPYC 7763 | 132,000 | 229,000 | 112,000 | 175,000 |

What makes the difference:

- **A peer is one 64-bit number.** Address, port and time of the last announce,
  in sorted lists per torrent. Finding a peer is a binary search over
  neighbouring memory, and answering is a copy.
- **HTTP is read in place.** A tracker needs a fraction of HTTP, so the parser
  reads only that and allocates nothing.
- **A new connection costs four system calls:** accept, receive, send, close.
  The answer is out before the poller hears of the connection.
- **UDP needs two,** and no connection state in the kernel at all.
- **Threads hardly meet.** Each has its own sockets on the same port. The peers
  are split into 64 stores with a lock each, and a separate thread does the
  cleaning up.

Several of these ideas come from the authors of opentracker and their talk
[Tracker fahrn](https://media.ccc.de/v/24c3-2355-de-trecker_fahrn) at 24C3 (2007,
in German), which is still the best hour on the subject.

## Quick start

```bash
docker run -d --name bloodtracker --network host --ulimit nofile=65536 \
  --read-only --cap-drop ALL --restart unless-stopped \
  ghcr.io/andreaskasper/bloodtracker
curl http://localhost:6969/health
```

Or with the [compose file](docker-compose.yml): `docker compose up -d`. The image
is for amd64 and arm64, and the same one is on Docker Hub as
[`andreaskasper/bloodtracker`](https://hub.docker.com/r/andreaskasper/bloodtracker).
Plain binaries are attached to each
[release](https://github.com/andreaskasper/bloodtracker/releases).

Then put one or both of these into a torrent, UDP first:

```
udp://tracker.example.com:6969/announce
http://tracker.example.com:6969/announce
```

There is no published image yet; the compose file builds one.

## Endpoints

| Path | What it does |
| --- | --- |
| `/announce` | Announce. Always answers with compact peers. `/announce.php` and other paths starting with `/a` work too, for old torrents. |
| `/scrape?info_hash=…` | Seeders, leechers and downloads of one or more torrents. Listing every torrent is refused. |
| `/metrics` | Prometheus text format |
| `/health` | `ok` |

## Configuration

Environment variables, all optional. A value that makes no sense stops the start
with a message instead of being replaced.

| Variable | Default | Purpose |
| --- | --- | --- |
| `BT_PORT` | `6969` | TCP and UDP port, on all addresses |
| `BT_BIND` | all addresses | One IPv4 and/or one IPv6 address to listen on, comma separated. Set it on a server with several addresses, or UDP answers may leave from the wrong one. |
| `BT_THREADS` | `1` | Threads that answer requests. One is plenty for most trackers. |
| `BT_UDP` | `1` | `0` turns UDP off |
| `BT_IPV6` | `1` | `0` turns IPv6 off. Without IPv6 on the machine it is skipped by itself. |
| `BT_ALLOWLIST` | — | File with the only torrents to track |
| `BT_BLOCKLIST` | — | File with torrents not to track. Use one of the two. |
| `BT_INTERVAL` | `1800` | Seconds between announces. Each answer varies by up to 1/16, so that clients do not return in waves. |
| `BT_MIN_INTERVAL` | half the interval | Shortest interval a client may use |
| `BT_PEER_TTL` | 1.5 intervals | Seconds until a silent peer is dropped |
| `BT_MAX_TORRENTS` | `1000000` | New torrents are refused beyond about this many |
| `BT_MAX_PEERS_PER_TORRENT` | `20000` | New peers are refused beyond this |
| `BT_MAX_CONNECTIONS` | `900` | HTTP connections waiting at the same time. Keep it below `ulimit -n`. |
| `BT_TRUSTED_PROXIES` | — | Addresses or networks whose `X-Forwarded-For` counts, comma separated |

> **Behind a reverse proxy,** set `BT_TRUSTED_PROXIES` to its address, for
> example `172.18.0.0/16` for a Docker network. Without it every peer appears to
> have the proxy's address, and nobody finds anybody. UDP does not go through a
> web proxy at all: publish that port directly.

### Allow list and block list

One `info_hash` in hex per line; `#` starts a comment.

```
# Debian 13.2 netinst amd64
0123456789abcdef0123456789abcdef01234567
```

After a change, send `SIGHUP`: `docker compose kill -s HUP bloodtracker` or
`systemctl reload bloodtracker`. Torrents that are no longer allowed go at once.
If the new file has a mistake, the log names the line and the old list stays.

## Metrics

All names start with `bloodtracker_`.

| Metric | Type | Labels |
| --- | --- | --- |
| `requests_total` | counter | `protocol`: `http`, `udp` |
| `announces_total` | counter | `event`: `update`, `started`, `completed`, `stopped` |
| `scrapes_total` | counter | |
| `rejected_total` | counter | `reason`: `invalid`, `full`, `denied` |
| `udp_dropped_total` | counter | |
| `torrents` | gauge | |
| `peers` | gauge | `role`: `seeder`, `leecher` |
| `peers_returned_total`, `peers_expired_total` | counter | |
| `connections_open` | gauge | |
| `connections_accepted_total`, `connections_refused_total` | counter | |
| `threads`, `uptime_seconds` | gauge | |

```yaml
scrape_configs:
  - job_name: bloodtracker
    static_configs:
      - targets: ["tracker.example.com:6969"]
```

`/metrics` sits on the public port and names neither torrents nor addresses.
Block the path in a proxy or firewall if the totals should stay private.

## What it does not do

- **No HTTPS.** A reverse proxy adds it.
- **No persistence.** After a restart the peers return with their next announce.
  Download counts start again at zero, also when a torrent's last peer is gone.
- **No invented peers.** Some trackers mix random addresses into their answers.
  Those belong to real people who have nothing to do with it.

Without an allow list the tracker is open: it tracks every hash that anybody
announces. Think about whether you want that before you open the port to the
internet.

## Build from source

Needs Blood 0.0.28, Clang 16 or newer and `lld`.

```bash
cd src
blood test
blood build --release --lto full -o ../build/bloodtracker
```

The binary expects a CPU from about 2013 on (x86-64-v3) or arm64. For anything
older, build with `BLOOD_CPU=generic`.

End to end, with two real clients that find each other through the tracker, a
round of broken input and some load:

```bash
pip install libtorrent prometheus_client
python3 test/e2e.py build/bloodtracker
```

## Project layout

```
.
├── Dockerfile
├── docker-compose.yml        # published image; docker-compose.build.yml builds it here
├── deploy/                   # systemd unit and kernel settings
├── docs/                     # the documentation site
├── test/
│   ├── e2e.py                # real clients, hostile input, load
│   └── bench/                # load generators for HTTP and UDP
└── src/
    ├── main.blood            # environment, threads, signals
    ├── server.blood          # event loop of a thread, both protocols
    ├── request.blood         # HTTP parser, percent-decoding
    ├── tracker.blood         # announce, scrape, HTTP responses
    ├── udp.blood             # UDP protocol and connection ids
    ├── swarm.blood           # peers of a torrent, both address families
    ├── world.blood           # what the threads share: stores, counters
    ├── access.blood          # allow list and block list
    ├── hash20.blood          # info_hash
    ├── proxy.blood           # client address behind a proxy
    ├── metrics.blood         # counters and exposition format
    └── *_tests.blood
```

## Documentation

- Docs site: <https://andreaskasper.github.io/bloodtracker/>
- Sources of the site: [`docs/`](docs)

## Contributing

Contributions are welcome. Open an issue or submit a pull request.

## License

MIT License, (c) 2026 Andreas Kasper. See `LICENSE`.

## Support the project

If this project saves you time, consider supporting its development:

[![donate via Patreon](https://img.shields.io/badge/Donate-Patreon-green.svg)](https://www.patreon.com/AndreasKasper)
[![donate via PayPal](https://img.shields.io/badge/Donate-PayPal-green.svg)](https://www.paypal.me/AndreasKasper)
[![donate via Ko-fi](https://img.shields.io/badge/Donate-Ko--fi-green.svg)](https://ko-fi.com/andreaskasper)
[![Sponsors](https://img.shields.io/github/sponsors/andreaskasper)](https://github.com/sponsors/andreaskasper)

---

Made by [Andreas Kasper](https://github.com/andreaskasper)
