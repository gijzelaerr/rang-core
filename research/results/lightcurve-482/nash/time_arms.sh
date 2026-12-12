#!/bin/bash
# Issue #482: `rang-core lightcurve` on a copy of dev-img-3k, base arm
# (9d766f5e, the branch's merge base) against the branch, interleaved.
# Usage: time_arms.sh <run root> <base worktree> <branch worktree> <threads>
# Run under `heavy_lock.py run --slots 12 --mem 32 -- nice -n 19 ionice -c3`.
# Configurations:
#   dyn : --no-images --channels-out 16, 32 positions (the DFT twice / once)
#   img : snapshots 1024^2 at 4 arcsec with --fits, --interval-steps 15 (15 intervals),
#         --channels-out 16, 32 positions (outside_grid runs)
#   img1: as img at 1 arcsec (no sample beyond the edge)
# One untimed warm-up of dyn (page cache), then base, branch x 3 per
# configuration. Wall and peak RSS by /usr/bin/time -v.
set -uo pipefail
. ~/.rang-env.sh
R=$1; BASE=$2; BRANCH=$3; THREADS=$4
MS=$R/inputs/dev-img-3k.ms
export RAYON_NUM_THREADS=$THREADS OMP_NUM_THREADS=$THREADS
mkdir -p "$R/runs" "$R/logs"
run() { # arm worktree config rep
  local arm=$1 wt=$2 cfg=$3 rep=$4 out=$R/runs/$3-$1-$4
  local args=(--no-receipt lightcurve "$MS" --positions "$R/inputs/positions.csv"
    --out "$out" --field 3 --no-model --channels-out 16)
  case $cfg in
    dyn) args+=(--no-images) ;;
    img) args+=(--interval-steps 15 --size 1024 --scale 4asec --fits) ;;
    img1) args+=(--interval-steps 15 --size 1024 --scale 1asec) ;;
  esac
  /usr/bin/time -v -o "$R/logs/$cfg-$arm-$rep.time" \
    "$wt/.venv/bin/rang-core" "${args[@]}" > "$R/logs/$cfg-$arm-$rep.log" 2>&1
  echo "$cfg $arm $rep rc=$? $(grep -E 'Elapsed|Maximum resident' "$R/logs/$cfg-$arm-$rep.time" | tr -s ' \t' ' ' | tr '\n' ';')" >> "$R/logs/readings.txt"
}
run warm "$BASE" dyn 0
for cfg in dyn img img1; do
  for rep in 1 2 3; do
    run base "$BASE" "$cfg" "$rep"
    run branch "$BRANCH" "$cfg" "$rep"
  done
done
echo done >> "$R/logs/readings.txt"
