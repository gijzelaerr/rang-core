#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Section 10 scoring, one shared hold after the exclusive one (nothing timed runs meanwhile):
# step 1's image check (G7's scorer, unchanged, on GD and pair 1's four WSClean models, then
# compare38.py), and step 3's (post-q.sh per round, q38.py check, then q38.py pairs).
#   heavy_lock.py run --slots 16 --mem 64 -- nice -n 19 ionice -c3 bash score.sh
set -uo pipefail
H=$(cd "$(dirname "$0")" && pwd)
. "$H/env.sh"
log() { echo "$(date --iso-8601=seconds) $*"; }
rc_all=0
S=$R/scores
if [ ! -f "$S/compare.json" ]; then
  mkdir -p "$S"
  export G7_MS=$R/inputs/cal.ms G7_EXAMPLES=$EX
  /usr/bin/time -v -o "$S/score.time" "$V/bin/python" -I "$H/../g7_score.py" "$S/scores.json" \
    GD="$R/ref/runs/GD-j16-r1/g-model.fits" \
    WN37="$R/v37/runs/WN-j16-r1/w-model.fits" WN38="$R/v38/runs/WN-j16-r1/w-model.fits" \
    WM37="$R/v37/runs/WM-j16-r1/w-model.fits" WM38="$R/v38/runs/WM-j16-r1/w-model.fits" \
    --check-dirty "$R/ref/runs/GD-j16-r1/g-dirty.fits" > "$S/score.log" 2>&1 \
    && "$V/bin/python" -I "$H/compare38.py" "$S/scores.json" "$S/compare.json" | tee "$S/compare.md" \
    || { log "STEP1-SCORE-FAILED"; rc_all=1; }
  rm -f "$S"/*-exact-residual.npy
fi
for n in q37-1 q38-1 q38-2 q38-3; do
  [ -f "$Q/$n/result.json" ] || { log "no round $n"; continue; }
  [ -f "$Q/post-$n.ok" ] && continue
  log "post $n"
  if bash "$H/post-q.sh" "$n" > "$W/logs/post-$n.log" 2>&1; then touch "$Q/post-$n.ok"; else log "post $n FAILED"; rc_all=1; fi
  bash "$H/clean.sh" "post-$n"
done
"$PY" "$H/q38.py" check > "$W/logs/check.log" 2>&1 && log "check equal" || { log "CHECK-DIFFERS"; rc_all=1; }
"$PY" "$H/q38.py" pairs > "$W/logs/pairs.log" 2>&1 && log "pairs done" || { log "PAIRS-FAILED"; rc_all=1; }
python3 -I "$H/tab38.py" > "$W/tab.md" 2>&1 || rc_all=1
log "SCORE-END rc=$rc_all"
exit $rc_all
