#!/bin/bash
# caracal-compare-430 row R0 (step 4, tier 2 quality pass), nash shared holds, nice 19.
# Stage 1: K, Q, post kq (then commit post/bounds.json); stage 2 (arg "r"): R, post r.
#   setsid nohup bash chain.sh [r] >> chain.log 2>&1 &
set -u
R=/home/gijs/rang-data/outputs/20261214-caracal-compare-R0
S=/home/gijs/rang-data/outputs/20261214-caracal-compare-S0
H=/home/gijs/Worktrees/rang/caracal-compare-430/research/results/caracal-compare-430
export PY=$S/venv/bin/python BPY=$S/bdsf-venv/bin/python RANG_VENV=$S/venv
L="python3 /home/gijs/Github/rang/tools/heavy_lock.py run --slots 16"
log() { echo "$(date --iso-8601=seconds) $*"; }
arm() {  # ARM MEM_GB
  [ -f "$R/runs/$1.ok" ] && return 0
  log "start $1 (hold 16 slots $2 GB)"
  $L --mem "$2" -- "$H/timed.sh" R0 "$1" "$R/runs"; rc=$?
  log "end $1 rc=$rc"; [ $rc = 0 ] && touch "$R/runs/$1.ok"; return $rc
}
post() {
  [ -f "$R/runs/post-$1.ok" ] && return 0
  log "start post $1"
  $L --mem 64 -- nice -n 19 ionice -c3 /usr/bin/time -v -o "$R/runs/post-$1.time" "$H/post.sh" R0 "$R/runs" "$1"; rc=$?
  log "end post $1 rc=$rc"; [ $rc = 0 ] && touch "$R/runs/post-$1.ok"; return $rc
}
mkdir -p "$R/runs"
if [ "${1:-}" = r ]; then
  arm R 48 && post r && log R0-R-DONE
else
  arm K 160 && arm Q 96 && post kq && log R0-KQ-DONE
fi
