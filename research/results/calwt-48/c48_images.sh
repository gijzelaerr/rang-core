#!/bin/bash
# SPDX-License-Identifier: MIT
# calwt-48 (#48), research/calwt-48.md M and N (images), glacier, Git Bash:
#   M: gemclean on Wf's MS (weights written, no -unit-weights) against gemclean
#      -unit-weights on U's MS: FITS byte-identical.
#   N: dirty Stokes V, natural and Briggs -0.5, per field, arms A (raw) and Wf.
set -euo pipefail
WT=/c/Users/gijsm/Worktrees/rang/calwt-48
PY=$WT/.venv/Scripts/python.exe
R=/d/rang/tmp/20261204-calwt-48/L
OUT=$R/img
LOCK="/c/Users/gijsm/Github/rang/.venv/Scripts/python.exe /c/Users/gijsm/Github/rang/tools/heavy_lock.py run"
mkdir -p "$OUT"
gc() { # name ms field weight... [extra]
  local name=$1 ms=$2 field=$3; shift 3
  $LOCK --slots 4 --mem 8 -- "$PY" -m rang.gemclean -name "$OUT/$name" -size 2048 2048 -scale 2asec \
    -pol V -niter 0 -data-column CORRECTED_DATA -field "$field" -no-update-model-required -j 4 "$@" "$ms" \
    > "$OUT/$name.log" 2>&1
}
for f in 0 1; do
  gc "M-Wf-f$f" "$R/Wf.ms" $f -weight natural
  gc "M-U-f$f" "$R/U.ms" $f -weight natural -unit-weights
  for arm in A Wf; do
    gc "N-$arm-f$f-nat" "$R/$arm.ms" $f -weight natural
    gc "N-$arm-f$f-b05" "$R/$arm.ms" $f -weight briggs -0.5
  done
done
echo images done
