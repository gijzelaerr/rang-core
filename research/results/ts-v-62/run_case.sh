#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# ts-v-62 driver for one case (tsv-dev or tsv-held): research/ts-v-62.md 8.
set -euo pipefail
export MSYS_NO_PATHCONV=1
case=$1
WT=/c/Users/gijsm/Worktrees/rang/ts-v-62
LOCK="C:/Users/gijsm/Github/rang/.venv/Scripts/python.exe C:/Users/gijsm/Github/rang/tools/heavy_lock.py run"
PY=C:/Users/gijsm/Worktrees/rang/ts-v-62/.venv/Scripts/python.exe
RC=C:/Users/gijsm/Worktrees/rang/ts-v-62/.venv/Scripts/rang-core.exe
MAINRC=C:/Users/gijsm/Github/rang/.venv/Scripts/rang-core.exe
WT_WSL=/mnt/c/Users/gijsm/Worktrees/rang/ts-v-62
D=/d/rang/tmp/20261204-ts-v-62
DW='D:/rang/tmp/20261204-ts-v-62'
WSL_BASE=/home/gijsm/Build/tmp/20261204-ts-v-62
UNC='//wsl.localhost/Ubuntu/home/gijsm/Build/tmp/20261204-ts-v-62'
LOG=$D/$case.timings.txt
stamp() { echo "$(date -u +%FT%TZ) $*" | tee -a "$LOG"; }
timed() { local name=$1; shift; local t0=$(date +%s); "$@"; stamp "$name $(( $(date +%s) - t0 )) s"; }
cd "$WT"
if [ ! -d "$D/$case.ms" ]; then
  timed sim $LOCK --slots 4 --mem 8 -- "$PY" examples/ts_v_sim.py "$case" "$DW"
fi
ms="$DW/$case.ms"; pos="$DW/$case.positions.csv"
common=(lightcurve "$ms" --field 3 --positions "$pos" --size 1024 --scale 2asec --channels-out 16)
if [ "$case" = tsv-dev ] && [ ! -d "$D/V0-main" ]; then
  timed V0-main $LOCK --slots 4 --mem 8 --no-lend -- "$MAINRC" --no-receipt "${common[@]}" --no-images --out "$DW/V0-main"
  timed V0-branch $LOCK --slots 4 --mem 8 --no-lend -- "$RC" --no-receipt "${common[@]}" --no-images --out "$DW/V0-branch"
fi
for arm in ms unit; do
  if [ ! -d "$D/$case-lc-$arm" ]; then
    timed "lc-I-$arm" $LOCK --slots 4 --mem 8 --no-lend -- "$RC" --no-receipt "${common[@]}" --weights $arm --fits --out "$DW/$case-lcI-$arm"
    timed "lc-V-$arm" $LOCK --slots 4 --mem 8 --no-lend -- "$RC" "${common[@]}" --weights $arm --stokes V --fits --out "$DW/$case-lc-$arm"
  fi
done
"$PY" research/results/ts-p1/frcount_flagrow.py "$ms" | tee "$D/$case.frcount.json"
for arm in ms unit; do
  mode=ms; [ $arm = unit ] && mode=unit
  w=$WSL_BASE/$case-$arm
  if ! wsl.exe -d Ubuntu -- test -f "$w/fold.txt"; then
    timed "fold-$arm" $LOCK --slots 2 --mem 8 -- wsl.exe -d Ubuntu -- bash "$WT_WSL/tools/oracles/ts-p1/fold_flagrow.sh" "/mnt/d/rang/tmp/20261204-ts-v-62/$case.ms" "$w" $mode
  fi
  for g in 1 16; do
    if ! wsl.exe -d Ubuntu -- test -f "$w/wsc-g$g/timing.txt"; then
      timed "wsclean-$arm-g$g" $LOCK --slots 4 --mem 8 --no-lend -- wsl.exe -d Ubuntu -- bash "$WT_WSL/tools/oracles/ts-v/wsclean_v.sh" "$w/$case.ms" "$w/wsc-g$g" 3 450 $g 1024 2asec 4
    fi
  done
  timed "score-$arm" $LOCK --slots 4 --mem 8 -- "$PY" examples/ts_v_measure.py "$ms" "$DW/$case.truth.json" "$DW/$case-lc-$arm" "$DW/$case-score-$arm.json" --wsclean-band "$UNC/$case-$arm/wsc-g1" --wsclean-groups "$UNC/$case-$arm/wsc-g16" --teeth || true
done
for arm in ms unit; do
  wsl.exe -d Ubuntu -- bash -c "cp $WSL_BASE/$case-$arm/fold.txt /mnt/d/rang/tmp/20261204-ts-v-62/$case-$arm.fold.txt; for g in 1 16; do cp $WSL_BASE/$case-$arm/wsc-g\$g/timing.txt /mnt/d/rang/tmp/20261204-ts-v-62/$case-$arm-wsc-g\$g.timing.txt; done"
done
stamp done
