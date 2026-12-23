#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Section 10.1's timed steps with section 10.4's RF arm, in ONE exclusive heavy_lock hold (chain.sh
# takes it; nothing here takes the lock again). The search ran first, under inner.sh (its runs
# and its 3.8 flags, win-<ARM>.flags, are reused); this script stops if they are missing.
#   1 5.2 at -j 16: GD/WN then GC/WM, three triples each (snelkat, 3.8, 3.7, rotating)
#   2 #430 R0s: R (rW), RF (rF), Q-conv 3.8 (q38), Q-conv 3.7 (q37), three rounds, rotating
#     R RF Q38 Q37 / RF Q38 Q37 R / Q38 Q37 R RF
#   3 5.2 at -j 1 (section 8's commands): GC/WM three triples, then GD/WN one triple
# Triples rotate snelkat, 3.8, 3.7 / 3.8, 3.7, snelkat / 3.7, snelkat, 3.8. 5.2 has no RF arm
# (10.4: GD and GC run without -mgain, and -fast-subminor needs it).
# A failed run is logged in failed.txt, kept and counted; the chain goes on. Markers: ok2/.
set -uo pipefail
H=$(cd "$(dirname "$0")" && pwd)
. "$H/env.sh"
log() { echo "$(date --iso-8601=seconds) $*"; }
export PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
mkdir -p "$W/ok2"
one() {  # TAG CMD...
  local t=$1 rc; shift
  [ -f "$W/ok2/$t" ] && return 0
  log "start $t"; "$@"; rc=$?; log "end $t rc=$rc"
  if [ $rc = 0 ]; then touch "$W/ok2/$t"; else echo "$t rc=$rc" >> "$W/failed.txt"; fi
}
order() {  # K S A B: triple K's order of snelkat S, 3.8 A and 3.7 B
  case $1 in 1) echo "$2 $3 $4" ;; 2) echo "$3 $4 $2" ;; 3) echo "$4 $2 $3" ;; esac
}
[ -s "$W/win-WN.flags" ] && [ -s "$W/win-WM.flags" ] && [ -f "$W/search.json" ] \
  || { log "no search result: stop"; exit 9; }
log "3.8 flags: WN $(cat "$W/win-WN.flags"), WM $(cat "$W/win-WM.flags")"
# 1. 5.2 at -j 16
for pr in GD:WN GC:WM; do
  g=${pr%:*} w=${pr#*:}
  for k in 1 2 3; do
    for x in $(order $k gem 38 37); do
      case $x in
        gem) one "$g-16-$k" python3 -I "$H/run38.py" gem16 "$g" $k ;;
        # shellcheck disable=SC2046
        38) one "$w-38-16-$k" python3 -I "$H/run38.py" j16 38 "$w" $k $(cat "$W/win-$w.flags") ;;
        37) one "$w-37-16-$k" python3 -I "$H/run38.py" j16 37 "$w" $k @shm ;;
      esac
    done
  done
done
log "STEP1-END"
# 2. #430 R0s, four arms
for k in 1 2 3; do
  case $k in 1) o="rW rF q38 q37" ;; 2) o="rF q38 q37 rW" ;; 3) o="q38 q37 rW rF" ;; esac
  for x in $o; do
    one "$x-$k" "$PY" "$H/q38.py" run "$x-$k"
    bash "$H/clean.sh" "$x-$k"
  done
done
log "STEP2-END"
# 3. 5.2 at -j 1
for pr in GC:WM:3 GD:WN:1; do
  IFS=: read -r g w n <<< "$pr"
  for ((k = 1; k <= n; k++)); do
    for x in $(order $k gem 38 37); do
      case $x in
        gem) one "$g-1-$k" python3 -I "$H/run38.py" gem1 "$g" $k ;;
        *) one "$w-$x-1-$k" python3 -I "$H/run38.py" j1 "$x" "$w" $k ;;
      esac
    done
  done
done
log "STEP3-END"
log "INNER-END"
