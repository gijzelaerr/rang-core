#!/bin/bash
# arm.sh <worktree> <fixture> <out-name> [expect bench.json] [stages...]
# One dev_bench arm with the per-pass apply profile; notes beside it.
set -u
W=$1; FX=$2; NAME=$3; EXP=${4:-}; shift 4 || shift $#
R=~/rang-data/outputs/20261209-apply-one-pass
cp $R/rang-core-prof $W/.venv/bin/rang-core-prof
sed -i "1s|.*|#!$W/.venv/bin/python|" $W/.venv/bin/rang-core-prof
chmod +x $W/.venv/bin/rang-core-prof
export APPLY_PASS_LOG=$R/$NAME.passes.jsonl
echo "start $(date -u +%FT%TZ) load $(cut -d' ' -f1-3 /proc/loadavg) commit $(git -C $W rev-parse --short HEAD)" > $R/$NAME.notes
ARGS=()
[ -n "$EXP" ] && ARGS+=(--expect "$EXP")
[ $# -gt 0 ] && ARGS+=(--stages "$@")
# dev-cal has no target rows: D's apply targets with the target field dropped
[ "$FX" = dev-cal ] && ARGS+=(--set "apply.targets=$(cat $R/dev-cal-targets.json)")
cd $W && $W/.venv/bin/python tools/dev_bench.py $FX --rang-core $W/.venv/bin/rang-core-prof \
  --threads 8 --out $R/$NAME "${ARGS[@]}" >> $R/$NAME.notes 2>&1
echo "rc $? end $(date -u +%FT%TZ) load $(cut -d' ' -f1-3 /proc/loadavg)" >> $R/$NAME.notes
