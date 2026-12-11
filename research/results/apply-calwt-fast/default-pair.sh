#!/bin/bash
# default-pair.sh: one dev-smoke identity pair at the fixture's own configuration
# (apply.calwt false, D's default), main then branch --expect, under the heavy lock.
set -u
R=~/rang-data/outputs/20261210-apply-calwt-fast
M=$HOME/Worktrees/rang/apply-calwt-fast-main; B=$HOME/Worktrees/rang/apply-calwt-fast
L="python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 8 --mem 24 -- nice -n 19 ionice -c3"
for a in m b; do
  W=$M; [ $a = b ] && W=$B
  EXP=(); [ $a = b ] && EXP=(--expect $R/def-dev-smoke-m/bench.json)
  echo "start $(date -u +%FT%TZ) load $(cut -d' ' -f1-3 /proc/loadavg) commit $(git -C $W rev-parse --short HEAD)" > $R/def-dev-smoke-$a.notes
  (cd $W && $L $W/.venv/bin/python tools/dev_bench.py dev-smoke --rang-core $W/.venv/bin/rang-core \
    --threads 8 --out $R/def-dev-smoke-$a "${EXP[@]}" >> $R/def-dev-smoke-$a.notes 2>&1)
  echo "rc $? end $(date -u +%FT%TZ) load $(cut -d' ' -f1-3 /proc/loadavg)" >> $R/def-dev-smoke-$a.notes
done
echo DONE > $R/default-pair.DONE
