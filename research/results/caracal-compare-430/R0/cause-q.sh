#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# #430 R0 flux-cause test: Q's final image (q.sh image 3) re-made with WSClean 3.7 and
# -auto-mask-nmiter 12, so it cleans to the 0.5 sigma global threshold as WSClean 3.6
# (K) did; then PyBDSF and the Q'-K pair as post.sh. Q's run.ms is only read
# (-no-update-model-required). Run in a shared heavy_lock hold.
# Usage: cause-q.sh RUN_ROOT
set -euo pipefail
source "$(dirname "$(realpath "$0")")/../common.sh"
root=$(realpath "$1"); ms=$root/Q/run.ms; out=$root/cause; mkdir -p "$out"; P=$root/post
size=$(row R0 img_npix); cell=$(row R0 dev.selfcal.img_cell); cell=${cell:-1.3}asec
( cd "$out" && /usr/bin/time -v -o "$out/image.time" apptainer exec "$CASA" wsclean -name "$out/img-3n" \
    -field 0 -data-column CORRECTED_DATA -weight briggs 0 -size "$size" "$size" -padding 1.3 \
    -scale "$cell" -niter 1000000 -gain 0.1 -mgain 0.9 -pol I \
    -channels-out 3 -join-channels -auto-threshold 0.5 -auto-mask 6 -auto-mask-nmiter 12 \
    -fit-spectral-pol 2 -save-source-list -no-mfs-weighting -no-update-model-required \
    -nwlayers-factor 3 -j 16 -abs-mem 100 -parallel-gridding 1 "$ms" > "$out/image.log" 2>&1 )
kdir=$(ls -d "$root"/K/output/continuum/image_* | sort -V | tail -1)
pre_K=$(ls "$kdir"/*-MFS-image.fits | head -1); pre_K=${pre_K%-MFS-image.fits}
"$BPY" "$F65/flux.py" bdsf "$out/img-3n" "$out/cat-Qn.json" > "$out/cat.log" 2>&1
"$PY" "$S65/score.py" final "$out/img-3n" "$pre_K" "$P/sources.json" "$out/final-Qn-K.json" > "$out/final.log" 2>&1
"$PY" "$F65/flux.py" pair "$out/img-3n" "$pre_K" "$out/final-Qn-K.json" "$out/flux-Qn-K.json" > "$out/pair.log" 2>&1
"$PY" "$F65/flux.py" bdsf-ratio "$out/flux-Qn-K.json" "$out/cat-Qn.json" "$P/cat-K.json" "$out/bdsf-Qn-K.json"
"$PY" "$CO/imgdiff.py" "$out/img-3n" "$pre_K" "$out/diff-Qn-K.json" > "$out/diff.log" 2>&1
grep -E "Stopped on|stopping criterion|global threshold" "$out/image.log" | tail -3
