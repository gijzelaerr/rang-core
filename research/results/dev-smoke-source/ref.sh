#!/bin/bash
# SPDX-License-Identifier: MIT
# the reference R: cut3k.py (selfcal-sensitivity's) on the partial copy, and its two images
set -eu
export RAYON_NUM_THREADS=6 OMP_NUM_THREADS=6
W=C:/Users/gijsm/Worktrees/rang/dev-smoke-source; S=D:/rang/tmp/20261203-dev-smoke-source
PY=$W/.venv/Scripts/python.exe
$PY $S/cut3k.py $S/fix3k $S/R.ms $S/R-cut.json $S/dsize-cut.json
mkdir -p $S/arms/R/image/ILTJ153010 $S/R3k
C="-weight briggs 0.5 -niter 1000000 -mgain 0.9 -auto-threshold 3.0 -wgridder-accuracy 0.0001 -join-channels -fit-spectral-pol 2 -auto-mask 5.0 -multiscale -data-column CORRECTED_DATA -field 3 -no-update-model-required -j 6"
date -Is
$PY -m rang.gemclean -name $S/arms/R/image/ILTJ153010/image -size 1536 1536 -scale 6asec -channels-out 2 -unit-weights -memory-limit 8 $C $S/R.ms > $S/arms/R/image.log 2>&1
date -Is
$PY -m rang.gemclean -name $S/R3k/image -size 3072 3072 -scale 3asec -channels-out 4 -multiscale-cache-gb 4 -nmiter 2 $C $S/R.ms > $S/R3k/image.log 2>&1
date -Is
