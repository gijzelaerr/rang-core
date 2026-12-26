#!/bin/bash
# SPDX-License-Identifier: MIT
# fast-subminor-674 amendment 1 and fast-subminor-r3 amendment 3, nash: build 9a7c0288's wheel,
# the UHF check pair (R-1, RF-1), then the L-band row on the same build. Every timed run
# exclusive; deletes nothing but the arms' own staged copies (r3rf/fsd as before).
#   setsid nohup nice -n 19 ionice -c3 bash chain.sh < /dev/null > /dev/null 2>&1 &
set -u
R=/home/gijs/rang-data/outputs/20261226-r3m
mkdir -p "$R/logs"
LOG=$R/chain.log
LOCK="python3 /home/gijs/Github/rang/tools/heavy_lock.py run"
NI="nice -n 19 ionice -c3"
PY=/home/gijs/rang-data/outputs/20261214-caracal-compare-S0/venv/bin/python
HERE=$(cd "$(dirname "$0")" && pwd)
U="python3 $HERE/../fast-subminor-674/fsd9a7.py"
L="python3 $HERE/r3m.py"
SPEED=/home/gijs/Worktrees/rang/speed-main-vs-070/research/results/speed-main-vs-070
log() { echo "$(date -Is) $*" >> "$LOG"; }
why="chain exited before its end"
trap 'echo "$(date -Is) $why" >> "$R/DONE"' EXIT
step() { local t=$1 rc; shift; log "start $t"; "$@" >> "$R/logs/$t.log" 2>&1; rc=$?; log "end $t rc=$rc"; return $rc; }
exclusive() {  # P NAME: up to 3 tries; rc 5 (neighbour load) waits and repeats
  local P=$1 n=$2 rc
  for try in 1 2 3; do
    $P done "$n" && return 0
    step "$n-try$try" $NI $LOCK -- $P run "$n"; rc=$?
    [ $rc -eq 0 ] && return 0
    [ $rc -eq 5 ] && { sleep 600; continue; }
    return $rc
  done
  return 0
}
log "R3M-START harness $(git -C "$HERE" rev-parse HEAD)"
git -C /home/gijs/Github/rang fetch -q origin >> "$R/logs/fetch.log" 2>&1
step build $LOCK --slots 16 --mem 24 -- timeout 5400 $NI env SPEED_T="$R" \
  $PY -I -c "import sys; sys.path.insert(0, '$SPEED'); import speed; speed.build('M9a7', '9a7c0288')" \
  || { why="STOPPED: build failed"; exit 1; }
# UHF check pair (fast-subminor-674 amendment 1); every prep first, so a broken input fails in minutes
step uhf-prep $LOCK --slots 2 --mem 8 -- timeout 3600 $NI $PY -I $HERE/../fast-subminor-674/fsd9a7.py prep \
  || { why="STOPPED at uhf-prep"; exit 1; }
# L-band row (fast-subminor-r3 amendment 3)
step l-prep $LOCK --slots 2 --mem 8 -- $NI $L prep || { why="STOPPED at l-prep"; exit 1; }
step l-fp-before $LOCK --slots 4 --mem 16 -- $NI $L fingerprint before || { why="STOPPED: target fingerprint differs"; exit 1; }
for n in R-1 RF-1; do exclusive "$U" "$n" || log "uhf $n failed (a result, recorded)"; done
step uhf-check $PY -I $HERE/../fast-subminor-674/fsd9a7.py check
for n in R-img RF-img; do exclusive "$L" "$n" || log "$n failed (a result, recorded)"; done
for n in R-img RF-img rfr; do step "post-$n" $LOCK --slots 16 --mem 64 -- $NI $L post "$n" || log "post $n failed"; done
$L score > "$R/l/score-image.out" 2>&1; log "score (image) rc=$?"
for n in R-c1 RF-c1 RF-c2 R-c2 R-c3 RF-c3; do exclusive "$L" "$n" || log "$n failed (a result, recorded)"; done
$L score > "$R/l/score.out" 2>&1; log "score rc=$?"
step l-fp-after $LOCK --slots 4 --mem 16 -- $NI $L fingerprint after || log "target fingerprint differs after the arms"
why="CHAIN-DONE: r3m finished"
