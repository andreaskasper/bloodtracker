# bloodtracker

A small BitTorrent tracker written in [Blood](https://blood-lang.org/). It speaks HTTP, keeps everything in RAM and exports Prometheus metrics.

> Blood is pre-alpha. This is an experiment, not something to run a large public tracker on.

| Path | What it does |
|---|---|
| `/announce` | BEP 3, always with compact IPv4 peers (BEP 23) |
| `/scrape?info_hash=...` | BEP 48, one or more hashes; listing every torrent is refused |
| `/metrics` | Prometheus text format |
| `/health` | `ok` |

## Run

Needs Blood 0.0.28 and Clang 16 or newer.

```sh
blood build --release -o build/bloodtracker
./build/bloodtracker
```

Or with Docker:

```sh
docker build -t bloodtracker .
docker run -p 6969:6969 bloodtracker
```

Clients use `http://your-host:6969/announce`.

## Settings

| Variable | Default | |
|---|---|---|
| `BT_PORT` | `6969` | TCP port, on all IPv4 addresses |
| `BT_INTERVAL` | `1800` | Seconds between announces |
| `BT_MIN_INTERVAL` | half the interval | Shortest interval a client may use |
| `BT_PEER_TTL` | 1.5 intervals | Seconds until a silent peer is dropped |
| `BT_MAX_TORRENTS` | `100000` | New torrents are refused beyond this |
| `BT_MAX_PEERS_PER_TORRENT` | `5000` | New peers are refused beyond this |
| `BT_MAX_CONNECTIONS` | `900` | Keep it below `ulimit -n` |
| `BT_TRUSTED_PROXIES` | none | Comma-separated IPs or networks whose `X-Forwarded-For` counts |

Behind a reverse proxy, set `BT_TRUSTED_PROXIES` to its address (for example `172.18.0.0/16` for a Docker network). Without it every peer appears to have the proxy's address. The proxy also has to provide HTTPS.

`/metrics` is on the same port as the tracker. Block the path in the proxy if the numbers should not be public.

## Metrics

All names start with `bloodtracker_`.

- **Swarm:** `torrents`, `peers{role}`, `peers_returned_total`, `peers_expired_total`
- **Requests:** `announces_total{event}`, `scrapes_total`, `rejected_total{reason}`
- **Server:** `connections_open`, `connections_accepted_total`, `connections_refused_total`, `uptime_seconds`

```yaml
scrape_configs:
  - job_name: bloodtracker
    static_configs:
      - targets: ["your-host:6969"]
```

## Limits

- IPv4 only, no UDP tracker protocol, no TLS.
- Open to every `info_hash`; there is no allow list yet.
- A restart forgets all peers. They come back with their next announce. Download counts start again at zero, and a torrent's count also goes when its last peer expires.
- Requests with characters in the query that a URL must escape get a 400.

## Code

| File | |
|---|---|
| `swarm.blood` | Peer store, no I/O and no clock |
| `tracker.blood` | Announce, scrape and routing |
| `query.blood`, `hash20.blood`, `proxy.blood` | Binary query values, hashes, client address |
| `metrics.blood` | Counters and text output |
| `server.blood` | Event loop. `pkg/http` parses the protocol, but its own server does not reveal the client's address |

```sh
blood test                                      # unit tests and a randomized comparison with a plain model
pip install libtorrent prometheus_client
python3 tests/e2e.py build/bloodtracker         # real client, hostile input, load
```
