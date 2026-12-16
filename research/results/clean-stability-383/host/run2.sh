#!/usr/bin/env bash
# #383 step 1b: the dev-smoke bench with its MS kept (build already done by run1.sh)
set -u
source ~/.rang-env.sh
W=/home/gijs/Worktrees/rang/clean-stability-383
R=/home/gijs/rang-data/outputs/20261216-stability-383
cd $W
s=$(date +%s); python3 /home/gijs/Github/rang/tools/heavy_lock.py run --slots 8 --mem 24 -- nice -n 19 ionice -c3 /usr/bin/time -v -o $R/logs/bench.time $R/venv/bin/python tools/dev_bench.py dev-smoke --keep --threads 8 --rang-core $R/venv/bin/rang-core --out $R/bench > $R/logs/bench.log 2>&1; echo "exit $? wall $(( $(date +%s)-s ))" > $R/logs/bench.done
