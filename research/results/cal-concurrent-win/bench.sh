#!/bin/bash
# Issue #455 cut timing on glacier: dev-smoke flag+calibrate, serial (RANG_CAL_CONCURRENT=0) vs concurrent, 3 interleaved, same build.
set -u
B=C:/Users/gijsm/Build/tmp/20261210-cal-concurrent-win; W=C:/Users/gijsm/Worktrees/rang/cal-concurrent-win
for r in 1 2 3; do
  for arm in serial conc; do
    v=1; [ $arm = serial ] && v=0
    exp=""; [ $arm = conc ] && exp="--expect $B/runs/serial-r$r/bench.json"
    t0=$(date +%s)
    RANG_CAL_CONCURRENT=$v python C:/Users/gijsm/Github/rang/tools/heavy_lock.py run --slots 10 --mem 16 --       $W/.venv/Scripts/python.exe $W/tools/dev_bench.py dev-smoke --stages flag calibrate       --fixtures $B/fixtures --d-cfg $B/dcfg --rang-core $W/.venv/Scripts/rang-core.exe --threads 8       --out $B/runs/$arm-r$r $exp > $B/runs/$arm-r$r.log 2>&1
    echo "$arm r$r rc=$? hold $(($(date +%s)-t0)) s"
  done
done
echo BENCH-DONE
