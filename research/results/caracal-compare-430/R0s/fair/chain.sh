#!/bin/bash
# SPDX-License-Identifier: MIT
# caracal-compare-430 amendment 14 on nash. One exclusive heavy_lock hold per part.
# Ends chain.log with CHAIN-DONE or CHAIN-FAILED.
#   setsid nohup bash chain.sh [prep|all] >> chain.log 2>&1 &
set -u
T=/home/gijs/rang-data/outputs/20261221-fair-430
F=/home/gijs/Worktrees/rang/fairness-430/research/results/caracal-compare-430/R0s/fair
PY=/home/gijs/rang-data/outputs/20261214-caracal-compare-S0/venv/bin/python
L="python3 /home/gijs/Github/rang/tools/heavy_lock.py run --"
log() { echo "$(date --iso-8601=seconds) $*"; }
trap 'rc=$?; [ $rc = 0 ] && log CHAIN-DONE || log "CHAIN-FAILED rc=$rc"' EXIT
export PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
part() {  # NAME ARGS...
  local n=$1; shift
  [ -f "$T/$n.ok" ] && return 0
  log "queue $n"
  $L nice -n 19 ionice -c3 bash -c 'date --iso-8601=seconds > "$1"; shift; exec "$@"' _ \
    "$T/$n.started" "$PY" "$F/fair.py" "$@"; rc=$?
  log "end $n rc=$rc"; [ $rc = 0 ] || exit $rc
  touch "$T/$n.ok"
}
part prep prep
[ "${1:-all}" = prep ] && exit 0
part search search
for id in r1-Q r1-W r1-V r2-W r2-V r2-Q r3-V r3-Q r3-W; do
  part "$id" run "$id"
  mkdir -p "$T/receipts/$id"
  cp "$T/$id/result.json" "$T/$id/measure.json" "$T/$id/provenance.json" "$T/$id/out/steps.tsv" "$T/receipts/$id/"
  case $id in r1-*) ;; *) bash "$F/clean-run.sh" "$id" ;; esac
done
