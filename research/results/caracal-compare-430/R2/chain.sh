#!/bin/bash
# caracal-compare-430 row R2 (step 6, tier 2 quality pass, amendment 8), nash shared
# 16-slot holds, nice 19. Staging (stage.sh) has passed before this runs.
#   kq: arm K (CARACal 1.2.2 end to end), arm Q (WSClean 3.7 single, amendment 7),
#       post kq with FLOOR = R0s's frozen bounds.json; then commit post/bounds.json
#   r:  arm R, post r (only after R2's bounds.json is committed)
#   setsid nohup bash chain.sh kq >> chain-kq.log 2>&1 &
# CLEARCAL is not set: it was established on UHF D only (X0). If phase B fails, the
# cause is found and recorded as a dated deviation before a rerun.
set -u
R=/home/gijs/rang-data/outputs/20261216-caracal-compare-R2/runs
S=/home/gijs/rang-data/outputs/20261214-caracal-compare-S0
H=/home/gijs/Worktrees/rang/caracal-430-r2/research/results/caracal-compare-430
# Amendment 10: arm R runs a build with GeMClean -major-iteration-mode single (#541),
# origin/main 59f73c17; the harness python (PY, BPY) stays S0's.
export PY=$S/venv/bin/python BPY=$S/bdsf-venv/bin/python
export RANG_VENV=/home/gijs/rang-data/outputs/20261216-caracal-compare-R2/venv-single
L="python3 /home/gijs/Github/rang/tools/heavy_lock.py run --slots 16"
log() { echo "$(date --iso-8601=seconds) $*"; }
arm() {  # ARM MEM_GB
  [ -f "$R/$1.ok" ] && return 0
  log "start $1 (hold 16 slots $2 GB)"
  $L --mem "$2" -- "$H/timed.sh" R2 "$1" "$R"; rc=$?
  log "end $1 rc=$rc"; [ $rc = 0 ] && touch "$R/$1.ok"; return $rc
}
post() {
  [ -f "$R/post-$1.ok" ] && return 0
  log "start post $1"
  $L --mem 64 -- nice -n 19 ionice -c3 /usr/bin/time -v -o "$R/post-$1.time" "$H/post.sh" R2 "$R" "$1"; rc=$?
  log "end post $1 rc=$rc"; [ $rc = 0 ] && touch "$R/post-$1.ok"; return $rc
}
case ${1:-} in
  kq) export FLOOR=$H/R0s/post/bounds.json   # committed before post kq reads it
      arm K 160 && arm Q 96 || exit 1
      until [ -f "$FLOOR" ]; do log "waiting for $FLOOR"; sleep 1800; done
      post kq && log R2-KQ-DONE ;;
  r)  [ -f "$H/R2/post/bounds.json" ] || { log "R2 bounds not committed"; exit 1; }
      [ "$(cat "$RANG_VENV/BUILD_COMMIT" 2>/dev/null)" = 59f73c17451b00c8659f8e1f8c31ea1346ff8d57 ] || { log "no 59f73c17 build in $RANG_VENV"; exit 1; }
      arm R 140 && post r && log R2-R-DONE ;;
  *) echo "stage kq|r"; exit 2 ;;
esac
