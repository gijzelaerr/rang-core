#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# g7-nash smoke (not timed): each arm's command line on a 512 x 512 cut, 100 iterations, 4 threads.
. "$(dirname "$0")/env.sh"
for a in GD GC WN WM; do
  $LOCK run --slots 4 --mem 24 -- $NICE python3 -I "$(dirname "$0")/g7_nash.py" smoke $a > "$R/smoke-$a.out" 2>&1; echo "$a rc=$?"
done
echo SMOKE-DONE
