#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# g7-nash accuracy (research/g7-nash.md section 4), after the timed chain: G7's exact scoring of
# the four -j 16 round-1 models and its class B table, one shared hold. Not timed for the claim.
#   setsid nohup bash post.sh >> $R/post.log 2>&1 < /dev/null &
set -euo pipefail
. "$(dirname "$0")/env.sh"
H=$(cd "$(dirname "$0")" && pwd)
export G7_MS=$R/inputs/cal.ms G7_RUNS=$R/runs G7_EXAMPLES=$EX
mkdir -p "$R/scores"
U=$R/runs
$LOCK run --slots 8 --mem 60 -- $NICE /usr/bin/time -v -o "$R/scores/score.time" \
  "$V/bin/python" -I "$H/g7_score.py" "$R/scores/scores.json" \
  GD="$U/GD-j16-r1/g-model.fits" GC="$U/GC-j16-r1/g-model.fits" \
  WN="$U/WN-j16-r1/w-model.fits" WM="$U/WM-j16-r1/w-model.fits" \
  --check-dirty "$U/GD-j16-r1/g-dirty.fits" > "$R/scores/score.log" 2>&1
"$V/bin/python" -I "$H/compare.py" "$R/scores/scores.json" "$R/scores/compare.json" | tee "$R/scores/compare.md"
echo POST-DONE
