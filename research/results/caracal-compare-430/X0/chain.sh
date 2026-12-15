#!/bin/bash
# caracal-compare-430 crosscal smoke X0 (engineering only): cut of UHF D, then k.sh's full
# path (CARACal phases A-D, no CLEARCAL) and r.sh's full path (flags-cal, rang-core run,
# split, weights, flags-target, selfcal). Q and post are not run.
set -u
X=/home/gijs/rang-data/outputs/20261214-caracal-compare-X0
S=/home/gijs/rang-data/outputs/20261214-caracal-compare-S0
H=/home/gijs/Worktrees/rang/caracal-compare-430/research/results/caracal-compare-430
export PY=$S/venv/bin/python BPY=$S/bdsf-venv/bin/python RANG_VENV=$S/venv
L="python3 /home/gijs/Github/rang/tools/heavy_lock.py run"
log() { echo "$(date --iso-8601=seconds) $*"; }
mkdir -p "$X/runs"
if [ ! -d "$X/d-cut.ms" ]; then
  log cut
  $L --slots 1 --mem 8 -- nice -n 19 ionice -c3 /usr/bin/time -v -o "$X/cut.time" "$PY" "$H/cut.py" \
    /home/gijs/rang-data/uhf-s/ms/1752418159.ms "$X/d-cut.ms" 1:20 2:10 3:0 4:40 5:0 > "$X/cut.json" || { log "cut failed"; exit 1; }
fi
arm() {
  [ -f "$X/runs/$1.ok" ] && return 0
  log "start $1 (16 slots $2 GB)"
  $L --slots 16 --mem "$2" -- "$H/timed.sh" X0 "$1" "$X/runs"; rc=$?
  log "end $1 rc=$rc"; [ $rc = 0 ] && touch "$X/runs/$1.ok"; return $rc
}
export CLEARCAL=1  # 2026-12-14: 1.2.2 without it failed as 8f7bb363 did (gaincal secondary: no MODEL_DATA array in row 39060)
arm K 128 && arm R 64 && log X0-DONE
