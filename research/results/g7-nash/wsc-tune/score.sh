#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Amendment 1 scoring (section 9.2-9.3): G7's scorer and compare.py, unchanged, on GD and GC
# (this amendment's gem runs) and the given WSClean runs, linked into a runs/ tree with the names
# the scripts expect. One shared hold.  score.sh TAG WN_RUN_DIR WM_RUN_DIR
set -euo pipefail
. "$(dirname "$0")/env.sh"
H=$(cd "$(dirname "$0")/.." && pwd)
T=$1; S=$R/scores-$T; U=$S/runs
mkdir -p "$U"
ln -sfn "$R/gem/runs/GD-j16-r1" "$U/GD-j16-r1"
ln -sfn "$R/gem/runs/GC-j16-r1" "$U/GC-j16-r1"
ln -sfn "$2" "$U/WN-j16-r1"
ln -sfn "$3" "$U/WM-j16-r1"
export G7_MS=$R/inputs/cal.ms G7_RUNS=$U G7_EXAMPLES=$EX
$LOCK run --slots 8 --mem 60 -- $NICE /usr/bin/time -v -o "$S/score.time" \
  "$V/bin/python" -I "$H/g7_score.py" "$S/scores.json" \
  GD="$U/GD-j16-r1/g-model.fits" GC="$U/GC-j16-r1/g-model.fits" \
  WN="$U/WN-j16-r1/w-model.fits" WM="$U/WM-j16-r1/w-model.fits" \
  --check-dirty "$U/GD-j16-r1/g-dirty.fits" > "$S/score.log" 2>&1
"$V/bin/python" -I "$H/compare.py" "$S/scores.json" "$S/compare.json" | tee "$S/compare.md"
rm -f "$S"/*-exact-residual.npy
echo "SCORE-DONE $T"
