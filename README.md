# bloodtracker

A BitTorrent tracker written in [Blood](https://blood-lang.org/) that puts speed
first and stays small: HTTP and UDP on one port, everything in RAM, two million
peers in 31 MB.


### Status & Stats

![Last Commit](https://img.shields.io/github/last-commit/andreaskasper/bloodtracker.svg)
![Commit Activity](https://img.shields.io/github/commit-activity/m/andreaskasper/bloodtracker.svg)
[![Issues](https://img.shields.io/github/issues/andreaskasper/bloodtracker.svg)](https://github.com/andreaskasper/bloodtracker/issues)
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
- **Protocols:** HTTP (BEP 3, 23, 48) and UDP (BEP 15) on port `6969`, IPv4
- **State:** in memory only; nothing about a peer is written to disk or logged
- **Footprint:** one thread, a binary of about 570 KB, 2.3 MB of RAM when idle

## How fast

One core of a 2.1 GHz Xeon VM, with the load generator on the other one. 20,000
torrents, 50 peers wanted per announce.

| | Requests per second | Tracker's own CPU time | With the kernel's |
| --- | ---: | ---: | ---: |
| UDP announce | 270,000 – 340,000 | 1.1 µs | 3.1 µs |
| HTTP, connection kept open | 120,000 – 170,000 | 1.7 µs | 6 µs |
| HTTP, new connection each time | 44,000 – 52,000 | 2.3 µs | 13 µs |

The last row is limited by the load generator, not by the tracker. Numbers from
a shared VM move by 20 % between runs; repeat them on your machine with
[`test/bench/`](test/bench).

What makes the difference:

- **A peer is one 64-bit number.** Address, port and time of the last announce,
  in sorted lists per torrent. Finding a peer is a binary search over
  neighbouring memory, and answering is a copy.
- **HTTP is read in place.** A tracker needs a fraction of HTTP, so the parser
  reads only that and allocates nothing.
- **A new connection costs four system calls:** accept, receive, send, close.
  The answer is out before the poller hears of the connection.
- **UDP needs two,** and no connection state in the kernel at all.

Several of these ideas come from the authors of opentracker and their talk
[Tracker fahrn](https://www.youtube.com/watch?v=Vzh8F408CJg) at 24C3 (2007, in
German), which is still the best hour on the subject.

## Quick start

```bash
git clone https://github.com/andreaskasper/bloodtracker
cd bloodtracker
docker compose up -d --build
curl http://localhost:6969/health
```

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
| `BT_PORT` | `6969` | TCP and UDP port, on all IPv4 addresses |
| `BT_UDP` | `1` | `0` turns UDP off |
| `BT_INTERVAL` | `1800` | Seconds between announces. Each answer varies by up to 1/16, so that clients do not return in waves. |
| `BT_MIN_INTERVAL` | half the interval | Shortest interval a client may use |
| `BT_PEER_TTL` | 1.5 intervals | Seconds until a silent peer is dropped |
| `BT_MAX_TORRENTS` | `1000000` | New torrents are refused beyond this |
| `BT_MAX_PEERS_PER_TORRENT` | `20000` | New peers are refused beyond this |
| `BT_MAX_CONNECTIONS` | `900` | HTTP connections waiting at the same time. Keep it below `ulimit -n`. |
| `BT_TRUSTED_PROXIES` | — | Addresses or networks whose `X-Forwarded-For` counts, comma separated |

> **Behind a reverse proxy,** set `BT_TRUSTED_PROXIES` to its address, for
> example `172.18.0.0/16` for a Docker network. Without it every peer appears to
> have the proxy's address, and nobody finds anybody. UDP does not go through a
> web proxy at all: publish that port directly.

## Metrics

All names start with `bloodtracker_`.

| Metric | Type | Labels |
| --- | --- | --- |
| `requests_total` | counter | `protocol`: `http`, `udp` |
| `announces_total` | counter | `event`: `update`, `started`, `completed`, `stopped` |
| `scrapes_total` | counter | |
| `rejected_total` | counter | `reason`: `invalid`, `full` |
| `udp_dropped_total` | counter | |
| `torrents` | gauge | |
| `peers` | gauge | `role`: `seeder`, `leecher` |
| `peers_returned_total`, `peers_expired_total` | counter | |
| `connections_open` | gauge | |
| `connections_accepted_total`, `connections_refused_total` | counter | |
| `uptime_seconds` | gauge | |

```yaml
scrape_configs:
  - job_name: bloodtracker
    static_configs:
      - targets: ["tracker.example.com:6969"]
```

`/metrics` sits on the public port and names neither torrents nor addresses.
Block the path in a proxy or firewall if the totals should stay private.

## What it does not do

- **No allow list.** It tracks every hash that anybody announces. If that is not
  what you want, do not put it on the open internet yet.
- **No IPv6, no HTTPS.** A reverse proxy adds HTTPS.
- **No persistence.** After a restart the peers return with their next announce.
  Download counts start again at zero, also when a torrent's last peer is gone.
- **One thread.** See the [roadmap](https://andreaskasper.github.io/bloodtracker/roadmap.html).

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
├── docker-compose.yml
├── deploy/                   # systemd unit and kernel settings
├── docs/                     # the documentation site
├── test/
│   ├── e2e.py                # real clients, hostile input, load
│   └── bench/                # load generators for HTTP and UDP, in C
└── src/
    ├── main.blood            # environment, sockets, exit codes
    ├── server.blood          # event loop for both protocols
    ├── request.blood         # HTTP parser, percent-decoding
    ├── tracker.blood         # announce, scrape, HTTP responses
    ├── udp.blood             # UDP protocol and connection ids
    ├── swarm.blood           # the peer store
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
