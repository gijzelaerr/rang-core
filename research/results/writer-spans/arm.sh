#!/bin/bash
# SPDX-License-Identifier: MIT
# arm.sh <worktree> <fixture> <out-name> [expect bench.json] [stages...]: one
# dev_bench arm through rang-core-timed, run from the worktree (dev_bench
# records its commit), phases in <out-name>.phases.jsonl, notes beside it
set -u
W=$1; FX=$2; NAME=$3; EXP=${4:-}; shift 4 || shift $#
R=~/rang-data/outputs/20261210-writer-spans
echo "start $(date -u +%FT%TZ) load $(cut -d" " -f1-3 /proc/loadavg) commit $(git -C $W rev-parse --short HEAD) held ${RANG_HEAVY_LOCK_HELD:-unset}" > $R/$NAME.notes
ARGS=()
[ -n "$EXP" ] && ARGS+=(--expect "$EXP")
[ $# -gt 0 ] && ARGS+=(--stages "$@")
# dev-cal has no target rows: D's apply targets without the target field (as #450)
[ "$FX" = dev-cal ] && ARGS+=(--set "apply.targets=$(cat $R/dev-cal-targets.json)")
export PHASE_OUT=$R/$NAME.phases.jsonl
rm -f "$PHASE_OUT"
cd $W && $W/.venv/bin/python tools/dev_bench.py $FX --rang-core $W/.venv/bin/rang-core-timed \
  --threads 8 --out $R/$NAME "${ARGS[@]}" >> $R/$NAME.notes 2>&1
echo "rc $? end $(date -u +%FT%TZ) load $(cut -d" " -f1-3 /proc/loadavg)" >> $R/$NAME.notes
