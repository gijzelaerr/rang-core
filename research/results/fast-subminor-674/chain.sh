#!/bin/bash
# fast-subminor-674 (research/fast-subminor-674.md): job 4's chain with the #674 build.
# Builds c5f9e261's wheel (speed-main-vs-070's speed.build), then prep, the six timed runs
# (exclusive each), post, pairs and score. Writes DONE in the run root.
set -u
T=/home/gijs/rang-data/outputs/20261226-fsd674
LOG=$T/chain.log
LOCK="python3 /home/gijs/Github/rang/tools/heavy_lock.py run"
PY=/home/gijs/rang-data/outputs/20261214-caracal-compare-S0/venv/bin/python
HERE=$(cd "$(dirname "$0")" && pwd)
F=$HERE/fsd674.py
SPEED=/home/gijs/Worktrees/rang/speed-main-vs-070/research/results/speed-main-vs-070
mkdir -p "$T/logs"
log() { echo "$(date -Is) $*" >> "$LOG"; }
quota_ok() {
  local used
  used=$(quota -w | awk '/^\//{print int($2/1048576)}')
  if [ $((used + $1)) -gt 9500 ]; then log "QUOTA $used G + $1 G over 9500 G"; return 1; fi
  log "quota $used G (+$1 G)"
}
step() { local t=$1 rc; shift; log "start $t"; "$@" >> "$T/logs/$t.log" 2>&1; rc=$?; log "end $t rc=$rc"; return $rc; }
log "FSD674-START"
git -C /home/gijs/Github/rang fetch -q origin claude/674-whole-psf >> "$T/logs/fetch.log" 2>&1
if ! step build $LOCK --slots 16 --mem 24 -- timeout 5400 nice -n 19 ionice -c3 env SPEED_T="$T" \
    $PY -I -c "import sys; sys.path.insert(0, '$SPEED'); import speed; speed.build('M674', 'c5f9e261')"; then
  log "FSD674-SKIPPED: build failed"; echo "$(date -Is) build failed" > "$T/DONE"; exit 1
fi
if step prep $LOCK --slots 2 --mem 8 -- timeout 3600 nice -n 19 ionice -c3 $PY -I $F prep; then
  for r in R-1 RF-1 R-2 RF-2 R-3 RF-3; do
    for try in 1 2 3; do
      python3 "$F" done "$r" && break
      quota_ok 60 || break 2
      step "$r-try$try" $LOCK -- timeout 5400 nice -n 19 ionice -c3 python3 "$F" run "$r"
      rc=$?
      [ $rc = 0 ] && break
      [ $rc = 5 ] && { sleep 600; continue; }
      log "$r failed rc=$rc: skipped"; break
    done
  done
  for r in R-1 RF-1 $(python3 "$F" differing); do
    quota_ok 40 && step "post-$r" $LOCK --slots 16 --mem 40 -- timeout 5400 nice -n 19 ionice -c3 python3 "$F" post "$r"
  done
  step pairs $LOCK --slots 4 --mem 16 -- timeout 7200 nice -n 19 ionice -c3 $PY -I "$F" pairs
  step score $LOCK --slots 1 --mem 4 -- timeout 600 nice -n 19 ionice -c3 $PY -I "$F" score
  log "FSD674-END rc=$?"
else
  log "FSD674-SKIPPED: prep failed"
fi
echo "$(date -Is) fsd674 attempted; see chain.log (FSD674-END)" > "$T/DONE"
