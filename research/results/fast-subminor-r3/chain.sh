#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# fast-subminor-r3 chain (research/fast-subminor-r3.md), nash. Waits for the WSClean 3.8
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
# 1. The WSClean 3.8 check first (at most 30 h).
for i in $(seq 1 360); do [ -f /home/gijs/rang-data/outputs/20261223-wsc38/DONE ] && break; sleep 300; done
[ -f /home/gijs/rang-data/outputs/20261223-wsc38/DONE ] || { why="ABANDONED: no 20261223-wsc38/DONE after 30 h"; exit 1; }
log "wsc38 DONE seen"
# 2. Disk for the upstream (about +600 G at its peak): wait at most 2 h for the quota.
for i in $(seq 1 24); do
  u=$(quota -w | tail -1 | awk '{print int($2/1048576)}')
  [ $((u + 600)) -le 9500 ] && break
  log "quota $u G: +600 G would pass 9,500 G; waiting"; sleep 300
done
u=$(quota -w | tail -1 | awk '{print int($2/1048576)}')
[ $((u + 600)) -le 9500 ] || { why="ABANDONED: quota $u G, the upstream needs about +600 G under the 9,500 G cap; nothing run"; exit 3; }
step() {  # NAME HOLD... -- CMD
  local n=$1; shift
  log "start $n"; "$@"; local rc=$?; log "end $n rc=$rc"; return $rc
}
step prep $lock --slots 4 --mem 8 -- $NI $P prep || { why="STOPPED at prep"; exit 1; }
step onegc $lock --slots 16 --mem 140 -- $NI $P onegc || { why="STOPPED at onegc (failed, or the replayed upstream differs from #430 R3: see onegc-differs.json)"; exit 1; }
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
