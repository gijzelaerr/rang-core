#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #78 phase 2: calibrate timed with the field cache on and off (main),
# 3 interleaved runs each, dev-smoke then dev-cal, after phase 1.
# Writes PHASE2.DONE only when every run exits 0 (PHASE2.FAILED otherwise).
set -uo pipefail
R=$HOME/rang-data/outputs/20261210-cal-read-once
cd "$R"
L=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 8 --mem 16 -- nice -n 19 ionice -c3)
for i in $(seq 1 180); do [ -e "$R/PHASE1.DONE" ] && break; sleep 60; done
[ -e "$R/PHASE1.DONE" ] || { echo "phase 1 not done" > "$R/PHASE2.FAILED"; exit 1; }
bad=0
for fx in dev-smoke dev-cal; do
  n=0
  for mode in off on on off off on; do
    n=$((n + 1)); tag=r$(( (n + 1) / 2 ))
    "${L[@]}" ./time.sh run "$fx" main "$mode" "$tag" || bad=1
  done
done
awk -F'\t' 'NR > 1 && $9 != 0 {exit 1}' "$R/times.tsv" || bad=1
if [ $bad = 0 ]; then date -Is > "$R/PHASE2.DONE"; else date -Is > "$R/PHASE2.FAILED"; fi
