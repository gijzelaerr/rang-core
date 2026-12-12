#!/bin/bash
# Issue #482: one run per arm with samples beyond the grid edge (8 arcsec
# pixels: the edge is at 12.9 kilolambda), so `outside_grid` counts on real
# data; the 4 arcsec runs of time_arms.sh count none. As `img` otherwise.
# Usage: img8.sh <run root> <base worktree> <branch worktree> <threads>
set -uo pipefail
. ~/.rang-env.sh
R=$1; THREADS=$4
export RAYON_NUM_THREADS=$THREADS OMP_NUM_THREADS=$THREADS
for pair in "base $2" "branch $3"; do
  set -- $pair
  /usr/bin/time -v -o "$R/logs/img8-$1-1.time" "$2/.venv/bin/rang-core" --no-receipt \
    lightcurve "$R/inputs/dev-img-3k.ms" --positions "$R/inputs/positions.csv" \
    --out "$R/runs/img8-$1-1" --field 3 --no-model --channels-out 16 \
    --interval-steps 15 --size 512 --scale 8asec --fits > "$R/logs/img8-$1-1.log" 2>&1
  echo "img8 $1 1 rc=$? $(grep -E 'Elapsed|Maximum resident' "$R/logs/img8-$1-1.time" | tr -s ' \t' ' ' | tr '\n' ';')" >> "$R/logs/readings.txt"
done
echo done8 >> "$R/logs/readings.txt"
