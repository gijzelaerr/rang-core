#!/bin/bash
# arm.sh <worktree> <fixture> <name> [expect bench.json]: one dev_bench arm with
# <worktree>'s build; tools/dev_bench.py from the branch in both arms (it hashes
# the flag versions, #457). dev-cal: calibrate and apply, D's apply targets
# without the target field.
set -u
R=~/rang-data/outputs/20261210-apply-setup; W=$1; FX=$2; NAME=$3; EXP=${4:-}
T=~/Worktrees/rang/apply-setup
echo "start $(date -u +%FT%TZ) load $(cut -d' ' -f1-3 /proc/loadavg) commit $(git -C $W rev-parse --short HEAD)" > $R/$NAME.notes
ARGS=()
[ -n "$EXP" ] && ARGS+=(--expect "$EXP")
[ "$FX" = dev-cal ] && ARGS+=(--stages calibrate apply --set "apply.targets=$(cat $R/dev-cal-targets.json)")
cd $T && $W/.venv/bin/python tools/dev_bench.py $FX --rang-core $W/.venv/bin/rang-core \
  --threads 8 --out $R/runs/$NAME "${ARGS[@]}" >> $R/$NAME.notes 2>&1
echo "rc $? end $(date -u +%FT%TZ) load $(cut -d' ' -f1-3 /proc/loadavg)" >> $R/$NAME.notes
