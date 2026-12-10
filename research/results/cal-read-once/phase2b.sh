#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #78 phase 2b: the dev-cal half of phase 2 again, after its six runs
# failed on a read-only copy (time.sh now makes the copy writable). Same
# protocol: 3 interleaved runs per arm, off on on off off on.
# Writes PHASE2B.DONE only when every run exits 0 (PHASE2B.FAILED otherwise).
set -uo pipefail
R=$HOME/rang-data/outputs/20261210-cal-read-once
cd "$R"
L=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 8 --mem 24 -- nice -n 19 ionice -c3)
bad=0
n=0
for mode in off on on off off on; do
  n=$((n + 1)); tag=r$(( (n + 1) / 2 ))
  "${L[@]}" ./time.sh run dev-cal main "$mode" "$tag" || bad=1
done
awk -F'\t' 'NR > 1 && $1 == "dev-cal" && $9 != 0 {exit 1}' "$R/times.tsv" || bad=1
if [ $bad = 0 ]; then date -Is > "$R/PHASE2B.DONE"; else date -Is > "$R/PHASE2B.FAILED"; fi
