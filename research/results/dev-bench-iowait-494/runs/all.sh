#!/bin/bash
# all.sh: build the worktree venv, then the dev_bench arms of issue #494, each
# under the heavy lock; DONE holds the exit codes.
set -u
R=~/rang-data/outputs/20261211-dev-bench-iowait-494
W=~/Worktrees/rang/dev-bench-iowait-494
L="python3 $HOME/Github/rang/tools/heavy_lock.py run"
echo "start $(date -u +%FT%TZ)" > $R/all.notes
$L --slots 8 --mem 16 -- nice -n 19 ionice -c3 bash $R/venv.sh $W >> $R/all.notes 2>&1
b=$?
$L --slots 8 --mem 24 -- nice -n 19 ionice -c3 bash $R/driver.sh >> $R/all.notes 2>&1
d=$?
echo "venv rc $b driver rc $d $(date -u +%FT%TZ)" > $R/DONE
