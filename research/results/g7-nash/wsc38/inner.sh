#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Section 10.1's timed runs, all inside ONE exclusive heavy_lock hold (chain.sh takes it; nothing
# here takes the lock again). Order:
#   0 search: GD, GC once; 3.8 with T4 and with T4 + -in-memory on WM and WN (-j 16); scored
#     only if a candidate is >= 2 % faster; select38.py writes each arm's 3.8 flags
#   1 5.2 at -j 16: GD/WN then GC/WM, three triples each (snelkat, 3.8, 3.7, rotating)
#   2 #430 R0s: R (rW), Q-conv 3.8 (q38), Q-conv 3.7 (q37), three triples, rotating
#   3 5.2 at -j 1 (section 8's commands): GC/WM three triples, then GD/WN one triple
# Rotation: triple 1 snelkat, 3.8, 3.7; triple 2 3.8, 3.7, snelkat; triple 3 3.7, snelkat, 3.8.
# A failed run is logged in failed.txt, kept and counted; the chain goes on.
set -uo pipefail
H=$(cd "$(dirname "$0")" && pwd)
. "$H/env.sh"
log() { echo "$(date --iso-8601=seconds) $*"; }
export PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
mkdir -p "$W/ok"
one() {  # TAG CMD...
  local t=$1 rc; shift
  [ -f "$W/ok/$t" ] && return 0
  log "start $t"; "$@"; rc=$?; log "end $t rc=$rc"
  if [ $rc = 0 ]; then touch "$W/ok/$t"; else echo "$t rc=$rc" >> "$W/failed.txt"; fi
}
order() {  # K S A B: triple K's order of snelkat S, 3.8 A and 3.7 B
  case $1 in 1) echo "$2 $3 $4" ;; 2) echo "$3 $4 $2" ;; 3) echo "$4 $2 $3" ;; esac
}
# 0. Search
one s-GD python3 -I "$H/run38.py" search gem GD
one s-GC python3 -I "$H/run38.py" search gem GC
one s-T4-WM python3 -I "$H/run38.py" search T4 WM @shm
one s-T4-WN python3 -I "$H/run38.py" search T4 WN @shm
one s-IM-WN python3 -I "$H/run38.py" search IM WN @shm -in-memory
one s-IM-WM python3 -I "$H/run38.py" search IM WM @shm -in-memory
f=$(python3 -I "$H/select38.py" walls)
log "search: >= 2 % faster: ${f:-none}"
if [ -n "$f" ] && [ ! -f "$R/search-score/compare.json" ]; then
  P=$R/search-gem/runs
  args=(GD="$P/GD-j16-r1/g-model.fits" GC="$P/GC-j16-r1/g-model.fits")
  pairs=""
  for a in $f; do
    args+=("$a=$R/search-IM/runs/$a-j16-r1/w-model.fits")
    if [ "$a" = WN ]; then pairs="$pairs WN-GD"; else pairs="$pairs WM-GC"; fi
  done
  bash "$H/score7.sh" "$R/search-score" "$P/GD-j16-r1/g" "$pairs" "${args[@]}" || log "search score failed"
fi
python3 -I "$H/select38.py" pick || { log "SELECT-FAILED"; exit 9; }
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
# 2. #430 R0s
for k in 1 2 3; do
  for x in $(order $k rW q38 q37); do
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
