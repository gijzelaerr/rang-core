#!/bin/bash
# SPDX-License-Identifier: MIT
# caracal-compare-430 amendment 16 on nash. Waits for amendment 15's chain to end well, then
# alternates Q and Q-conv: one exclusive hold per timed run, a shared hold per scoring.
# One MS of this chain exists at a time. Ends chain.log with CHAIN-DONE or CHAIN-FAILED.
#   setsid nohup bash chain.sh >> chain.log 2>&1 < /dev/null &
set -u
T=/home/gijs/rang-data/outputs/20261221-q-scatter-430
KT=/home/gijs/rang-data/outputs/20261221-tier1-K-fair/chain.log
F=/home/gijs/Worktrees/rang/q-scatter-430/research/results/caracal-compare-430/R0s/scatter
PY=/home/gijs/rang-data/outputs/20261214-caracal-compare-S0/venv/bin/python
LOCK="python3 /home/gijs/Github/rang/tools/heavy_lock.py run"
N="nice -n 19 ionice -c3"
log() { echo "$(date --iso-8601=seconds) $*"; }
trap 'rc=$?; [ $rc = 0 ] && log CHAIN-DONE || log "CHAIN-FAILED rc=$rc"' EXIT
export PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
part() {  # NAME CMD...
  local n=$1 rc; shift
  [ -f "$T/$n.ok" ] && return 0
  log "queue $n"; "$@"; rc=$?; log "end $n rc=$rc"
  [ $rc = 0 ] || exit $rc
  touch "$T/$n.ok"
}
quota() {  # GB: refuse a copy that would pass the cap
  local u; u=$(quota_used); log "quota ${u:-?} G, next up to $1 G"
  [ -n "$u" ] && [ $((u + $1)) -le 9800 ] || { log "STOP quota"; exit 3; }
}
quota_used() { command quota -w | awk '$1 ~ /^\// {sub(/\*/, "", $2); print int($2/1048576); exit}'; }
score() {
  part "post-$1" scored "$1"
  bash "$F/clean-run.sh" "post-$1"
}
scored() { quota 55; $LOCK --slots 16 --mem 64 -- $N bash "$F/post-one.sh" "$1"; }

log "wait for amendment 15"
for ((i = 0; i < 1440; i++)); do  # at most 24 h
  last=$(tail -1 "$KT")
  case $last in *CHAIN-DONE*) break ;; *CHAIN-FAILED*) log "amendment 15 failed: $last"; exit 6 ;; esac
  sleep 60
done
case $last in *CHAIN-DONE*) ;; *) log "waited 24 h"; exit 7 ;; esac

for n in s1 c1 s2 c2 s3 c3; do
  part "$n" $LOCK -- $N "$PY" "$F/scatter.py" run "$n"
  bash "$F/clean-run.sh" "$n"
  score "$n"
done
for n in iD iC; do part "$n" $LOCK -- $N "$PY" "$F/scatter.py" image3 "$n"; done
score iC
part check $LOCK --slots 2 --mem 8 -- $N "$PY" "$F/scatter.py" check
part pairs $LOCK --slots 4 --mem 16 -- $N "$PY" "$F/scatter.py" pairs
