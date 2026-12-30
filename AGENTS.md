This is a Blood package; the code is in `src/`. Run `blood guide` for the language and `blood guide std` for signatures.
After edits run `blood check`, `blood lint` and `blood test` in `src/`, then `python3 test/e2e.py build/bloodtracker` from the root.
Speed comes first: measure with `test/bench/` before and after touching `server.blood`, `request.blood`, `world.blood`, `swarm.blood` or `udp.blood`.
