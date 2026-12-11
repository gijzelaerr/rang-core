#!/bin/bash
# prep.sh <worktree> <fixture>: run the stages before apply, MS kept, for the apply probes
# dev-smoke: flag calibrate; dev-cal: calibrate (D's apply targets without the target field)
set -u
R=~/rang-data/outputs/20261210-flagversion-save; W=$1; FX=$2
ARGS=(--stages flag calibrate)
[ "$FX" = dev-cal ] && ARGS=(--stages calibrate --set "apply.targets=$(cat $R/dev-cal-targets.json)")
cd $W && $W/.venv/bin/python tools/dev_bench.py $FX --rang-core $W/.venv/bin/rang-core \
  --threads 8 --out $R/prep-$FX --keep "${ARGS[@]}" > $R/prep-$FX.log 2>&1
echo "rc $?" >> $R/prep-$FX.log
