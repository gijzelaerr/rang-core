#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# flux-gap-65-repeat (research/flux-gap-65-repeat.md section 7, stage 3): venv,
# inputs, config check, arm R+ then arm O*, validity V, F1, #65's scoring, the
# flux pairs and amendment 1's Xg13. Every heavy step in its own heavy_lock hold, normal priority,
# nice 19 ionice -c3. Writes $R/DONE or $R/FAILED (with the failing step).
# Run detached: nohup setsid chain.sh WORKTREE < /dev/null > $R/chain.out 2>&1 &
set -uo pipefail
H=$(dirname "$(realpath "$0")")
FG=$H/../flux-gap-65
S65=$H/../selfcal-caracal-65
MF=$H/../selfcal-madflags
wt=$1
R=${RUN_ROOT:-$HOME/rang-data/outputs/20261210-flux-gap-65-repeat}
B=${BUILD:-$HOME/Build/tmp/20261210-flux-gap-65-repeat}
export RUN_ROOT=$R BUILD=$B
mkdir -p "$R/res" "$B"
rm -f "$R/DONE" "$R/FAILED"
step=start
trap 'echo "$(date --iso-8601=seconds) failed at $step" > "$R/FAILED"' ERR
set -E -e
lock() {  # slots mem cmd...
  local s=$1 m=$2; shift 2
  env -u RANG_HEAVY_LOCK_HELD RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy \
    RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 \
    python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots "$s" --mem "$m" -- "$@"
}
log() { echo "$(date --iso-8601=seconds) $*"; }
PY=$B/venv/bin/python
log "chain start, harness $(git -C "$H" rev-parse HEAD)"
quota -s | tail -2
if [ ! -x "$B/venv/bin/rang-core" ]; then
  step=build; log build
  lock 8 8 nice -n 19 ionice -c3 /usr/bin/time -v -o "$B/build.time" \
    "$FG/build.sh" "$wt" "$B/venv" > "$B/build.log" 2>&1
fi
step=stage; log stage
lock 1 4 nice -n 19 ionice -c3 /usr/bin/time -v -o "$R/res/time-stage.txt" \
  "$H/stage.sh" > "$R/stage.out" 2>&1
step=config-check; log "config check"
"$B/venv/bin/rang-core" config check "$H/rang-cut-repeat.yaml" "$R/base.ms" > "$R/res/config-check.out" 2>&1
for spec in "Rp c1-Rp 48" "Ows c1-Ows 96"; do
  set -- $spec
  if [ -f "$R/runs/$2/measure.json" ] && grep -q "^rc=0" "$R/runs/$2/provenance.txt"; then continue; fi
  step=$2; log "start $2"
  lock 16 "$3" "$H/run_one.sh" "$1" "$2"
  log "end $2"
done
step=V; log "validity V"
"$PY" "$H/check_arm.py" "$R/runs/c1-Rp/out/run" "$R/res/V.json"
step=F1; log F1
lock 2 8 nice -n 19 ionice -c3 /usr/bin/time -v -o "$R/res/time-f1.txt" "$PY" "$MF/f1.py" \
  "$R/base.ms" "$R/runs/c1-Rp/run.ms" "$R/runs/c1-Ows/run.ms" "$R/res/f1.json" > "$R/res/f1.out" 2>&1
if [ ! -f "$R/score/cut1/final.json" ]; then
  step=score; log score
  lock 16 12 nice -n 19 ionice -c3 /usr/bin/time -v -o "$R/res/time-score.txt" \
    "$FG/score_all.sh" cut1 cut c1-Rp c1-Ows > "$R/res/score.out" 2>&1
fi
SRC=$S65/runs/score/cut1/final-vs-Ows.json
rp=$(echo "$R"/runs/c1-Rp/out/run/selfcal/*/final)/image
o=$R/runs/c1-Ows/out/img-3
step=flux; log "flux pairs"
lock 4 8 nice -n 19 ionice -c3 /usr/bin/time -v -o "$R/res/time-flux.txt" \
  "$PY" "$FG/flux.py" pair "$rp" "$o" "$SRC" "$R/res/Rp-O.json" > "$R/res/Rp-O.out" 2>&1
lock 4 8 nice -n 19 ionice -c3 "$PY" "$FG/flux.py" pair "$o" "$R/ref/Ows65/img-3" "$SRC" "$R/res/O-O65.json" > "$R/res/O-O65.out" 2>&1
if [ ! -f "$R/cross/Xg13/image-MFS-image.fits" ]; then
  step=Xg13; log Xg13
  lock 16 20 nice -n 19 ionice -c3 "$H/xg13.sh" > "$R/res/xg13.out" 2>&1
fi
lock 4 8 nice -n 19 ionice -c3 "$PY" "$FG/flux.py" pair "$rp" "$R/cross/Xg13/image" "$SRC" "$R/res/Rp-Xg13.json" > "$R/res/Rp-Xg13.out" 2>&1
lock 4 8 nice -n 19 ionice -c3 "$PY" "$FG/flux.py" pair "$R/cross/Xg13/image" "$o" "$SRC" "$R/res/Xg13-O.json" > "$R/res/Xg13-O.out" 2>&1
lock 4 8 nice -n 19 ionice -c3 "$PY" "$S65/score.py" final "$o" "$R/ref/Ows65/img-3" \
  "$H/../selfcal-strategy/runs/sources.json" "$R/res/final-O-O65.json" > "$R/res/final-O-O65.out" 2>&1
log "chain done"
date --iso-8601=seconds > "$R/DONE"
