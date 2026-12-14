#!/bin/bash
# Issue #482 (phasor recurrence): `rang-core lightcurve` on this task's copy
# of dev-img-3k, base (origin/main c547a067) against the branch, interleaved.
# Usage: time_arms.sh <threads>
# Run under `heavy_lock.py run --slots 10 --mem 24 -- nice -n 19 ionice -c3`.
# Configurations (those of the first part of #482, research/results/lightcurve-482):
#   dyn : --no-images --channels-out 16, 32 positions, 225 intervals
#   img : snapshots 1024^2 at 4 arcsec with --fits, --interval-steps 15 (15 intervals),
#         --channels-out 16, 32 positions
# One untimed warm-up of dyn (page cache), then base, branch x 3 per
# configuration, then one run per configuration of the branch build with
# RANG_LIGHTCURVE_METHOD=direct (arm `direct`: main's bytes expected).
# Wall and peak RSS by /usr/bin/time -v.
set -uo pipefail
. ~/.rang-env.sh
R=$HOME/rang-data/outputs/20261214-lc-phasor-482
BASE=$R/wt-base; BRANCH=$R/wt-branch; THREADS=$1
MS=$R/inputs/dev-img-3k.ms
export RAYON_NUM_THREADS=$THREADS OMP_NUM_THREADS=$THREADS
unset RANG_LIGHTCURVE_METHOD
mkdir -p "$R/runs" "$R/logs"
run() { # arm worktree config rep
  local arm=$1 wt=$2 cfg=$3 rep=$4 out=$R/runs/$3-$1-$4
  local args=(--no-receipt lightcurve "$MS" --positions "$R/inputs/positions.csv"
    --out "$out" --field 3 --no-model --channels-out 16)
  case $cfg in
    dyn) args+=(--no-images) ;;
    img) args+=(--interval-steps 15 --size 1024 --scale 4asec --fits) ;;
  esac
  /usr/bin/time -v -o "$R/logs/$cfg-$arm-$rep.time" \
    "$wt/.venv/bin/rang-core" "${args[@]}" > "$R/logs/$cfg-$arm-$rep.log" 2>&1
  echo "$cfg $arm $rep rc=$? load=$(cut -d' ' -f1 /proc/loadavg) $(grep -E 'Elapsed|Maximum resident' "$R/logs/$cfg-$arm-$rep.time" | tr -s ' \t' ' ' | tr '\n' ';')" >> "$R/logs/readings.txt"
}
date -Is >> "$R/logs/readings.txt"
run warm "$BASE" dyn 0
for cfg in dyn img; do
  for rep in 1 2 3; do
    run base "$BASE" "$cfg" "$rep"
    run branch "$BRANCH" "$cfg" "$rep"
  done
done
export RANG_LIGHTCURVE_METHOD=direct
run direct "$BRANCH" dyn 1
run direct "$BRANCH" img 1
unset RANG_LIGHTCURVE_METHOD
date -Is >> "$R/logs/readings.txt"
echo done >> "$R/logs/readings.txt"
