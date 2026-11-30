#!/bin/bash
# main fused vs main with the copy forced into a separate pass (probe), alternating, exclusive, 16 threads.
set -u
B=/d/rang/tmp/20261130-selfcal-apply; R=/d/rang/tmp/20261130-run-speed
M=/c/Users/gijsm/Github/rang; WT='C:\Users\gijsm\Worktrees\rang\selfcal-apply-speed\python'
L="python $M/tools/heavy_lock.py run"
cd $M
arm() { # name probe expect
  echo "$(date -Is) START $1" >> $B/steps.log
  export PYTHONPATH="$WT"; if [ "$2" = 1 ]; then export RANG_PROBE_SEPARATE_COPY=1; else unset RANG_PROBE_SEPARATE_COPY; fi
  $L -- $M/.venv/Scripts/python.exe $M/tools/dev_bench.py dev-smoke --fixtures $R/fixtures --d-cfg $R/Dcfg \
    --rang-core $M/.venv/Scripts/rang-core.exe --threads 16 --out $B/$1 ${3:+--expect $3} > $B/$1.out 2>&1
  echo "$(date -Is) END $1 rc=$?" >> $B/steps.log
}
arm fused-1 0
arm sep-1 1 $B/fused-1/bench.json
arm fused-2 0 $B/fused-1/bench.json
arm sep-2 1 $B/fused-1/bench.json
echo "$(date -Is) ALL DONE" >> $B/steps.log
