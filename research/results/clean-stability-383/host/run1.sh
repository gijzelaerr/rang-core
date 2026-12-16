#!/usr/bin/env bash
# #383 step 1: build, then the dev-smoke bench with its MS kept (input of the selfcal final clean)
set -u
source ~/.rang-env.sh
W=/home/gijs/Worktrees/rang/clean-stability-383
R=/home/gijs/rang-data/outputs/20261216-stability-383
L="python3 /home/gijs/Github/rang/tools/heavy_lock.py"
cd $R
s=$(date +%s); $L run --slots 8 --mem 16 -- nice -n 19 ionice -c3 ./build.sh > logs/build.log 2>&1; echo "exit $? wall $(( $(date +%s)-s ))" > logs/build.done
grep -q BUILD-DONE logs/build.log || exit 1
cd $W
s=$(date +%s); $L run --slots 8 --mem 24 -- nice -n 19 ionice -c3 /usr/bin/time -v -o $R/logs/bench.time $R/venv/bin/python tools/dev_bench.py dev-smoke --keep --threads 8 --rang-core $R/venv/bin/rang-core --out $R/bench > $R/logs/bench.log 2>&1; echo "exit $? wall $(( $(date +%s)-s ))" > $R/logs/bench.done
