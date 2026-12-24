#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Section 10.1 scoring, one shared hold after the exclusive one (nothing timed runs meanwhile):
# 5.2's image check on triple 1's -j 16 models (G7's scorer and compare38.py: 3.8 against 3.7,
# and each WSClean model against its GeMClean pair), then #430's (post-q.sh per Q-conv run,
# post-rf.sh per RF run, q38.py check, q38.py pairs), rfcheck.py (10.4), then tab38.py.
#   heavy_lock.py run --slots 16 --mem 64 -- nice -n 19 ionice -c3 bash score.sh
set -uo pipefail
H=$(cd "$(dirname "$0")" && pwd)
. "$H/env.sh"
log() { echo "$(date --iso-8601=seconds) $*"; }
rc_all=0
if [ ! -f "$R/scores/compare.json" ]; then
  G=$R/gem/runs
  bash "$H/score7.sh" "$R/scores" "$G/GD-j16-r1/g" \
    "WN38-WN37 WM38-WM37 WN38-GD WN37-GD WM38-GC WM37-GC" \
    GD="$G/GD-j16-r1/g-model.fits" GC="$G/GC-j16-r1/g-model.fits" \
    WN37="$R/v37/runs/WN-j16-r1/w-model.fits" WN38="$R/v38/runs/WN-j16-r1/w-model.fits" \
    WM37="$R/v37/runs/WM-j16-r1/w-model.fits" WM38="$R/v38/runs/WM-j16-r1/w-model.fits" \
    && log "5.2 image check done" || { log "5.2 SCORE-FAILED"; rc_all=1; }
fi
for n in q37-1 q38-1 q37-2 q38-2 q37-3 q38-3; do
  [ -f "$Q/$n/result.json" ] || { log "no run $n"; continue; }
  [ -f "$Q/$n/post-ok" ] && continue
  log "post $n"
  if bash "$H/post-q.sh" "$n" > "$W/logs/post-$n.log" 2>&1; then touch "$Q/$n/post-ok"; else log "post $n FAILED"; rc_all=1; fi
  bash "$H/clean.sh" "post-$n"
done
for n in rF-1 rF-2 rF-3; do  # section 10.4: RF's R scores (catalogue, gains, Q1)
  [ -f "$Q/$n/result.json" ] || { log "no run $n"; continue; }
  [ -f "$Q/post-$n.ok" ] && continue
  log "post $n"
  if bash "$H/post-rf.sh" "$n" > "$W/logs/post-$n.log" 2>&1; then touch "$Q/post-$n.ok"; else log "post $n FAILED"; rc_all=1; fi
  bash "$H/clean.sh" "post-$n"
done
"$PY" "$H/q38.py" check > "$W/logs/check.log" 2>&1 && log "check equal" || { log "CHECK-DIFFERS"; rc_all=1; }
"$PY" "$H/q38.py" pairs > "$W/logs/pairs.log" 2>&1 && log "pairs done" || { log "PAIRS-FAILED"; rc_all=1; }
for s in build run compare; do  # section 10.4 item 4: RF's build against #633 step 1's (main)
  "$PY" "$H/rfcheck.py" $s >> "$W/logs/rfcheck.log" 2>&1 || { log "rfcheck $s FAILED"; rc_all=1; break; }
done
python3 -I "$H/tab38.py" > "$W/tab.md" 2>&1 || rc_all=1
log "SCORE-END rc=$rc_all"
exit $rc_all
