#!/bin/bash
# SPDX-License-Identifier: MIT
# P10 at D size: one GeMClean run (research/p10-fourier-minor.md, sections 7 and 8).
# Usage, inside one heavy_lock hold: dsize_arm.sh LABEL off|on MS PEAK_GB [GeMClean arguments...]
# The settings common to the arms are in dsize_settings.txt beside this script, or in the file
# named by DSIZE_SETTINGS there (section 8: dsize_limit8_settings.txt).
set -euo pipefail
label=$1; mode=$2; ms=$3; peak=$4; shift 4
W=C:/Users/gijsm/Worktrees/rang/p10-dsize
O=D:/rang/tmp/20261202-p10-dsize
HERE=$W/research/results/p10-fourier-minor
R=$O/runs/$label
[ -e "$R" ] && { echo "$R exists"; exit 1; }
mkdir -p "$R"
case $mode in off) opt=() ;; on) opt=(-multiscale-fourier-resync) ;; *) exit 2 ;; esac
sha256sum "$W/python/rang/_core.pyd" | cut -c1-64 > "$R/extension.sha256"
git -C "$W" rev-parse HEAD > "$R/commit.txt"
echo "$(date -Is) START $label" >> "$O/steps.log"
set +e
"$W/.venv/Scripts/python.exe" "$W/research/results/gemclean-mem-loop/guard.py" "$R/guard.jsonl" "$peak" -- \
  "$W/.venv/Scripts/python.exe" -m rang.gemclean -name "$R/img" $(cat "$HERE/${DSIZE_SETTINGS:-dsize_settings.txt}") \
  "${opt[@]}" "$@" "$ms" > "$R/log.txt" 2>&1
rc=$?
set -e
echo "$(date -Is) END $label rc=$rc" >> "$O/steps.log"
grep -h "channels at once\|memory limit\|caches and one lane\|^guard" "$R/log.txt" || true
[ $rc -eq 0 ] || exit $rc
(cd "$R" && sha256sum img-*.fits > fits.sha256)
