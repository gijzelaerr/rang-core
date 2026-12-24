#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# fast-subminor-r3 chain 2 (research/fast-subminor-r3.md, amendment 2: resume on the kept
# replay, no wait and no replay; then as chain.sh), nash. Waits for the WSClean 3.8
# check's DONE, then: prep and the replayed upstream (shared holds), the image runs
# R, RF, Q(3.8) (one exclusive hold each), the posts (shared), the cost pairs
# R RF, RF R, R RF (exclusive), the score. Writes T/DONE on every exit, with the reason.
#   setsid nohup nice -n 19 ionice -c3 bash chain.sh >> T/chain.log 2>&1 < /dev/null &
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd); T=/home/gijs/rang-data/outputs/20261224-r3rf
lock="python3 /home/gijs/Github/rang/tools/heavy_lock.py run"
NI="nice -n 19 ionice -c3"
P="python3 $here/r3rf.py"
mkdir -p "$T/logs"
why="chain exited before its end"
finish() { echo "$(date -Is) $why" | tee -a "$T/DONE"; }
trap finish EXIT
log() { echo "$(date -Is) $*"; }
log "harness $(git -C "$here" rev-parse HEAD)"
# Amendment 2 (resume): no wait, no replay; item 3a again on the kept R/target.ms.
step() {  # NAME HOLD... -- CMD
  local n=$1; shift
  log "start $n"; "$@"; local rc=$?; log "end $n rc=$rc"; return $rc
}
step recheck $lock --slots 4 --mem 16 -- $NI $P recheck || { why="STOPPED at recheck (amendment 2: see recheck-differs.json)"; exit 1; }
exclusive() {  # NAME: up to 3 tries; exit 5 (neighbour load) waits and repeats
  local n=$1
  for try in 1 2 3; do
    $P done "$n" && return 0
    log "$n try $try"
    $NI $lock -- $P run "$n"; local rc=$?
    log "$n rc=$rc"
    [ $rc -eq 0 ] && return 0
    [ $rc -eq 5 ] && { sleep 600; continue; }
    return $rc
  done
  return 0   # three neighbour-loaded tries: kept, marked invalid for cost
}
for n in R-img RF-img Q38; do exclusive "$n" || log "$n failed (a result, recorded)"; done
step post-q $lock --slots 16 --mem 64 -- $NI $P post q || log "post q failed"
for n in R-img RF-img; do step "post-$n" $lock --slots 16 --mem 64 -- $NI $P post "$n" || log "post $n failed"; done
step rfr $lock --slots 4 --mem 16 -- $NI $P post rfr || log "rfr failed"
$P score > "$T/score-image.out" 2>&1; log "score (image) rc=$?"
for n in R-c1 RF-c1 RF-c2 R-c2 R-c3 RF-c3; do exclusive "$n" || log "$n failed (a result, recorded)"; done
$P score > "$T/score.out" 2>&1; log "score rc=$?"
why="CHAIN-DONE: all r3rf nash work finished"
