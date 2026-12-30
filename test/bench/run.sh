#!/bin/bash
# Measures a built tracker with one and more threads: test/bench/run.sh build/bloodtracker
# The load generators share the machine, so with N cores expect the best result around N/2 threads.
set -eu
bin=$(realpath "$1")
here=$(dirname "$(realpath "$0")")
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
clang -O3 -o "$out/http" "$here/http_load.c"
clang -O3 -o "$out/udp" "$here/udp_load.c"
cores=$(nproc)
generators=$((cores > 2 ? cores / 2 : 1))
ulimit -n 20000 2>/dev/null || true
port=17000

total() { # runs the generators side by side and adds up their rates
  for _ in $(seq "$generators"); do "$@" & done | grep -oE '[0-9]+ req/s' | awk '{s += $1} END {printf "%d", s}'
}

grep -m1 'model name' /proc/cpuinfo || true
echo "$cores cores, $generators load generators"
echo "| Threads | UDP | HTTP, kept open | HTTP, new connections |"
echo "| ---: | ---: | ---: | ---: |"
for threads in 1 2 $((cores > 2 ? cores : 0)); do
  [ "$threads" -gt 0 ] || continue
  port=$((port + 1))
  BT_PORT=$port BT_THREADS=$threads BT_MAX_CONNECTIONS=10000 "$bin" 2>/dev/null &
  pid=$!
  sleep 1
  "$out/udp" $port 16 32 3 >/dev/null
  udp=$(total "$out/udp" $port 16 32 6)
  kept=$(total "$out/http" $port 64 6 1)
  fresh=$(total "$out/http" $port 64 6 0)
  echo "| $threads | $udp | $kept | $fresh |"
  kill $pid
  wait $pid || true
done
