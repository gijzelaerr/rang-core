#!/bin/bash
# SPDX-License-Identifier: MIT
# reader-667-nash (research/reader-667-nash.md), nash. Waits for r3m's CHAIN-DONE (the L-band row),
# then: build V (in prep) and M, the smoke trial, the six timed runs (one exclusive hold each),
# compare. Deletes only what speed.py deletes (each run's own staged MS). Writes DONE.
#   setsid nohup nice -n 19 ionice -c3 bash chain.sh < /dev/null > /dev/null 2>&1 &
set -u
T=/home/gijs/rang-data/outputs/20261226-r667
mkdir -p "$T/logs"
LOG=$T/chain.log
LOCK="python3 /home/gijs/Github/rang/tools/heavy_lock.py run"
NI="nice -n 19 ionice -c3"
PY=/home/gijs/rang-data/outputs/20261214-caracal-compare-S0/venv/bin/python
HERE=$(cd "$(dirname "$0")" && pwd)
P="python3 $HERE/r667.py"
log() { echo "$(date -Is) $*" >> "$LOG"; }
why="chain exited before its end"
trap 'echo "$(date -Is) $why" >> "$T/DONE"' EXIT
step() { local t=$1 rc; shift; log "start $t"; "$@" >> "$T/logs/$t.log" 2>&1; rc=$?; log "end $t rc=$rc"; return $rc; }
log "R667-START harness $(git -C "$HERE" rev-parse HEAD)"
until grep -q "CHAIN-DONE\|STOPPED\|exited before" /home/gijs/rang-data/outputs/20261226-r3m/DONE 2>/dev/null; do sleep 300; done
log "r3m done: $(tail -1 /home/gijs/rang-data/outputs/20261226-r3m/DONE)"
git -C /home/gijs/Github/rang fetch -q origin >> "$T/logs/fetch.log" 2>&1
step prep $LOCK --slots 16 --mem 24 -- timeout 5400 $NI $PY -I $HERE/r667.py prep || { why="STOPPED at prep"; exit 1; }
step build $LOCK --slots 16 --mem 24 -- timeout 5400 $NI $PY -I $HERE/r667.py build || { why="STOPPED at build"; exit 1; }
for n in smoke-V smoke-M V-r1 M-r1 M-r2 V-r2 V-r3 M-r3; do
  for try in 1 2 3; do
    $P done "$n" && break
    step "$n-try$try" $NI $LOCK -- $P run "$n"; rc=$?
    [ $rc -eq 0 ] && break
    [ $rc -eq 5 ] && { sleep 600; continue; }
    log "$n failed rc=$rc (a result, recorded)"; break
  done
done
$P compare smoke > "$T/compare-smoke.out" 2>&1; log "compare smoke rc=$?"
$P compare > "$T/compare.out" 2>&1; log "compare rc=$?"
why="CHAIN-DONE: r667 finished"
