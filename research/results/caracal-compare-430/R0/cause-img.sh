#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# #430 R0 flux-cause test: one arm's final selfcal data re-imaged with a chosen WSClean
# build and q.sh's argv (CARACal's), then PyBDSF and the pair against K as post.sh.
# The MS is only read (-no-update-model-required). Run in a shared heavy_lock hold.
# Usage: cause-img.sh RUN_ROOT NAME SIF MS [extra wsclean args]
#   K37: WSClean 3.7 ($CASA) on K's CORRECTED_DATA (K/msdir/base-ILTJ153010-corr.ms)
#   Q36: WSClean 3.6 (CARACal's stimela_wsclean_1.8.0.sif) on Q's CORRECTED_DATA (Q/run.ms)
set -euo pipefail
source "$(dirname "$(realpath "$0")")/../common.sh"
root=$(realpath "$1"); name=$2; sif=$3; ms=$4; shift 4
out=$root/cause/$name; mkdir -p "$out"; P=$root/post
size=$(row R0 img_npix); cell=$(row R0 dev.selfcal.img_cell); cell=${cell:-1.3}asec
( cd "$out" && /usr/bin/time -v -o "$out/image.time" apptainer exec "$sif" wsclean -name "$out/img" \
    -field 0 -data-column CORRECTED_DATA -weight briggs 0 -size "$size" "$size" -padding 1.3 \
    -scale "$cell" -niter 1000000 -gain 0.1 -mgain 0.9 -pol I \
    -channels-out 3 -join-channels -auto-threshold 0.5 -auto-mask 6 \
    -fit-spectral-pol 2 -save-source-list -no-mf-weighting -no-update-model-required \
    -wstack-nwlayers-factor 3 -j 16 -abs-mem 100 -parallel-gridding 1 "$@" "$ms" > "$out/image.log" 2>&1 )
kdir=$(ls -d "$root"/K/output/continuum/image_* | sort -V | tail -1)
pre_K=$(ls "$kdir"/*-MFS-image.fits | head -1); pre_K=${pre_K%-MFS-image.fits}
"$BPY" "$F65/flux.py" bdsf "$out/img" "$out/cat.json" > "$out/cat.log" 2>&1
"$PY" "$S65/score.py" final "$out/img" "$pre_K" "$P/sources.json" "$out/final-K.json" > "$out/final.log" 2>&1
"$PY" "$F65/flux.py" pair "$out/img" "$pre_K" "$out/final-K.json" "$out/flux-K.json" > "$out/pair.log" 2>&1
"$PY" "$F65/flux.py" bdsf-ratio "$out/flux-K.json" "$out/cat.json" "$P/cat-K.json" "$out/bdsf-K.json"
"$PY" "$CO/imgdiff.py" "$out/img" "$pre_K" "$out/diff-K.json" > "$out/diff.log" 2>&1
grep -E "WSClean version|Stopped on|stopping criterion|global threshold" "$out/image.log" | tail -4
