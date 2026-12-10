#!/bin/bash
# arm.sh <worktree> <fixture> <out-name> <processes> [expect bench.json] [stages...]
# One dev_bench arm, plain rang-core (no profile: the overlap runs), notes beside it.
set -u
W=$1; FX=$2; NAME=$3; P=$4; EXP=${5:-}; shift 5 || shift $#
R=~/rang-data/outputs/20261210-apply-overlap
echo "start $(date -u +%FT%TZ) load $(cut -d" " -f1-3 /proc/loadavg) commit $(git -C $W rev-parse --short HEAD)" > $R/$NAME.notes
ARGS=(--set data.processes=$P)
[ "$P" != 1 ] && ARGS+=(--set data.memory_limit_gb=24)
[ -n "$EXP" ] && ARGS+=(--expect "$EXP")
[ $# -gt 0 ] && ARGS+=(--stages "$@")
# dev-cal has no target rows: D's apply targets with the target field dropped
[ "$FX" = dev-cal ] && ARGS+=(--set "apply.targets=$(cat $R/dev-cal-targets.json)")
cd $W && $W/.venv/bin/python tools/dev_bench.py $FX --rang-core $W/.venv/bin/rang-core \
  --threads 8 --out $R/$NAME "${ARGS[@]}" >> $R/$NAME.notes 2>&1
echo "rc $? end $(date -u +%FT%TZ) load $(cut -d" " -f1-3 /proc/loadavg)" >> $R/$NAME.notes
