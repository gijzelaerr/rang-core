#!/bin/bash
# prep.sh <worktree> <fixture>: the stages before apply, MS kept, apply.calwt true in
# the written configuration (D's uhf-dev.yaml has false), for the apply probes.
# dev-smoke: flag calibrate; dev-cal: calibrate (D's apply targets without the target field)
set -u
R=~/rang-data/outputs/20261210-apply-calwt-fast; W=$1; FX=$2
ARGS=(--stages flag calibrate --set apply.calwt=true)
[ "$FX" = dev-cal ] && ARGS=(--stages calibrate --set apply.calwt=true --set "apply.targets=$(cat $R/dev-cal-targets.json)")
s=$(date +%s)
cd $W && $W/.venv/bin/python tools/dev_bench.py $FX --rang-core $W/.venv/bin/rang-core \
  --threads 8 --out $R/prep-$FX --keep "${ARGS[@]}" > $R/prep-$FX.log 2>&1
echo "rc $? wall $(( $(date +%s) - s )) s" >> $R/prep-$FX.log
