#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# caracal-compare-430 amendment 7: one image of R0s's plant test (and of R's calibration
# diagnostic). The MS is only read (-no-update-model-required). Run in a heavy_lock hold.
# Usage: plant-img.sh ROUTE PREFIX MS COLUMN
#   wsc36   WSClean 3.6, CARACal's stimela_wsclean_1.8.0.sif (arm K's imager)
#   wsc37s  WSClean 3.7 ($CASA), -major-iteration-mode single (arm Q from amendment 7)
#   wsc37d  WSClean 3.7, its default dual mode (the control)
#   gem     GeMClean of $RANG_VENV with arm R's final-image argv (R0's selfcal receipt)
#   dirty   WSClean 3.7, -niter 0 (the sign check)
# The WSClean argv is cause-img.sh's (flux-cause.md), which reproduced K with 3.6.
set -euo pipefail
source "$(dirname "$(realpath "$0")")/common.sh"
route=$1; pre=$2; ms=$3; col=$4
pr=${PLANT_ROW:-R0s}   # R3's diagnostic (amendment 13.3): PLANT_ROW=R3
size=$(row "$pr" img_npix); cell=$(row "$pr" dev.selfcal.img_cell); cell=${cell:-1.3}asec
mkdir -p "$(dirname "$pre")"; cd "$(dirname "$pre")"
wsc=(-name "$pre" -field 0 -data-column "$col" -weight briggs 0 -size "$size" "$size" -padding 1.3
  -scale "$cell" -niter 1000000 -gain 0.1 -mgain 0.9 -pol I -channels-out 3 -join-channels
  -auto-threshold 0.5 -auto-mask 6 -fit-spectral-pol 2 -no-mf-weighting -no-update-model-required
  -wstack-nwlayers-factor 3 -j 16 -abs-mem 100 -parallel-gridding 1)
case $route in
  wsc36) apptainer exec "$CARACAL_IMAGES/stimela_wsclean_1.8.0.sif" wsclean "${wsc[@]}" "$ms" ;;
  wsc37s) apptainer exec "$CASA" wsclean "${wsc[@]}" -major-iteration-mode single "$ms" ;;
  wsc37d) apptainer exec "$CASA" wsclean "${wsc[@]}" "$ms" ;;
  gem) : "${RANG_VENV:?}"
    "$RANG_VENV/bin/python" -m rang.gemclean -name "$pre" -size "$size" "$size" -scale "$cell" \
      -weight briggs 0.0 -niter 1000000 -gain 0.1 -mgain 0.9 -auto-threshold 0.5 -j 16 \
      -wgridder-accuracy 0.0001 -channels-out 3 -join-channels -fit-spectral-pol 2 -auto-mask 6.0 \
      -data-column "$col" -field 0 -no-update-model-required -memory-limit 48 -no-mf-weighting \
      -padding 1.3 "$ms" ;;
  dirty) apptainer exec "$CASA" wsclean -name "$pre" -field 0 -data-column "$col" -weight briggs 0 \
      -size "$size" "$size" -scale "$cell" -niter 0 -pol I -j 16 -use-wgridder \
      -no-update-model-required "$ms" ;;
  *) echo "route $route"; exit 2 ;;
esac
