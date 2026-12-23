#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Section 10's timed runs, all inside ONE exclusive heavy_lock hold (chain.sh takes it; nothing
# here takes the lock again). Order 1, 3, 2 as frozen:
#   ref: GD once (untimed for the rule; GD's beam, sigma and dirty image for step 1's image check)
#   1: WN+T4 3.7, 3.8 alternating, three pairs; then WM+T4 the same way (-j 16)
#   3: R0s Q-conv rounds q37-1 (anchor), q38-1, q38-2, q38-3 (one anchor: 3.7, 3.8, 3.8, 3.8)
#   2: -j 1 WM (no T4), 3.7 then 3.8, only if the host is still free (see below)
# A failed run is logged, kept and counted; the chain goes on to the next run.
set -uo pipefail
H=$(cd "$(dirname "$0")" && pwd)
. "$H/env.sh"
log() { echo "$(date --iso-8601=seconds) $*"; }
export PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
mkdir -p "$W/ok"
t0=$(date +%s)
one() {  # TAG CMD...
  local t=$1 rc; shift
  [ -f "$W/ok/$t" ] && return 0
  log "start $t"; "$@"; rc=$?; log "end $t rc=$rc"
  if [ $rc = 0 ]; then touch "$W/ok/$t"; else echo "$t rc=$rc" >> "$W/failed.txt"; fi
}
one ref python3 -I "$H/run38.py" ref
for p in 1 2 3; do
  one WN-37-$p python3 -I "$H/run38.py" j16 37 WN $p
  one WN-38-$p python3 -I "$H/run38.py" j16 38 WN $p
done
for p in 1 2 3; do
  one WM-37-$p python3 -I "$H/run38.py" j16 37 WM $p
  one WM-38-$p python3 -I "$H/run38.py" j16 38 WM $p
done
log "STEP1-END"
for n in q37-1 q38-1 q38-2 q38-3; do
  one "$n" "$PY" "$H/q38.py" run "$n"
  bash "$H/clean.sh" "$n"
done
log "STEP3-END"
# Step 2's "host still free" (post hoc, 2026-12-23, written before any run): no other job waits
# in heavy_lock's queue, and the hold has lasted at most 4.5 h (the plan's 3-3.5 h, plus margin).
el=$(( $(date +%s) - t0 ))
q=$(python3 /home/gijs/Github/rang/tools/heavy_lock.py status | grep -c '^queue')
log "step 2 test: hold ${el} s, queued jobs ${q}"
if [ "$q" = 0 ] && [ "$el" -le 16200 ]; then
  one j1-37 python3 -I "$H/run38.py" j1 37
  one j1-38 python3 -I "$H/run38.py" j1 38
  log "STEP2-END"
else
  log "STEP2-NOT-RUN"; echo "step 2 not run: hold ${el} s, queued ${q}" > "$W/step2-not-run.txt"
fi
log "INNER-END"
