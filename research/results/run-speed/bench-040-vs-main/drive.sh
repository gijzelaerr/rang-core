#!/bin/bash
# Task 1: dev-smoke-df config on main x2 (shared 6 slots, 6 threads).
# Task 2: Df-dropped config (2dcc8e0b's dev_bench.py) v0.4.0 vs main, exclusive, 16 threads, v040/main/main/v040.
set -u
B=/d/rang/tmp/20261130-bench-040; R=/d/rang/tmp/20261130-run-speed
MA=/c/Users/gijsm/Worktrees/rang/dev-smoke-df; V4=/c/Users/gijsm/Worktrees/rang/bench-040-v040
L="python /c/Users/gijsm/Github/rang/tools/heavy_lock.py run"
cd /c/Users/gijsm/Github/rang
arm() { # name wt bench lockargs threads [expect]
  echo "$(date -Is) START $1" >> $B/steps.log
  $L $4 -- $2/.venv/Scripts/python.exe $3 dev-smoke --fixtures $R/fixtures --d-cfg $R/Dcfg \
    --rang-core $2/.venv/Scripts/rang-core.exe --threads $5 --out $B/$1 ${6:+--expect $6} > $B/$1.out 2>&1
  echo "$(date -Is) END $1 rc=$?" >> $B/steps.log
}
arm df-main-1 $MA $MA/tools/dev_bench.py "--slots 6 --mem 16" 6
arm df-main-2 $MA $MA/tools/dev_bench.py "--slots 6 --mem 16" 6 $B/df-main-1/bench.json
arm t-v040-1 $V4 $B/dev_bench_nodf.py "" 16
arm t-main-1 $MA $B/dev_bench_nodf.py "" 16 $B/t-v040-1/bench.json
arm t-main-2 $MA $B/dev_bench_nodf.py "" 16 $B/t-main-1/bench.json
arm t-v040-2 $V4 $B/dev_bench_nodf.py "" 16 $B/t-v040-1/bench.json
echo "$(date -Is) ALL DONE" >> $B/steps.log
