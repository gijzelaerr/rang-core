#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# cpu-430 chain (research/cpu-attribution-430.md 4): one exclusive heavy_lock hold per run.
# Usage: nohup nice -n 19 ionice -c3 bash chain.sh [NAME...] > T/chain.log 2>&1 &
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd); T=/home/gijs/rang-data/outputs/20261223-cpu-430
lock=/home/gijs/Github/rang/tools/heavy_lock.py
runs=("$@")
[ ${#runs[@]} -gt 0 ] || runs=(P-W P-M P-Q
  S-N16-r1 S-N12-r1 S-N8-r1 S-N4-r1
  S-N12-r2 S-N8-r2 S-N4-r2 S-N16-r2
  S-N8-r3 S-N4-r3 S-N16-r3 S-N12-r3
  P1-Q P1-M)
for r in "${runs[@]}"; do
  for try in 1 2 3; do
    python3 "$here/cpu430.py" done "$r" && break
    echo "$(date -Is) $r try $try"
    nice -n 19 ionice -c3 python3 "$lock" run -- python3 "$here/cpu430.py" run "$r"
    rc=$?
    echo "$(date -Is) $r rc=$rc"
    [ $rc -eq 0 ] && break
    [ $rc -eq 5 ] && { sleep 600; continue; }   # neighbour load: kept, wait, repeat
    echo "$(date -Is) CHAIN-STOPPED at $r"; exit $rc
  done
done
echo "$(date -Is) CHAIN-DONE"
