#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# #541 cut: run RUN (J|P|M) with IMAGER (gem|gemmain|wsc) and MODE (single|dual|none).
set -euo pipefail
run=$1 imager=$2 mode=$3
common=(-size 1024 1024 -scale 1.5asec -niter 1000000 -gain 0.1 -nmiter ${NMITER:-1000} -pol I -data-column DATA -no-update-model-required -j 4)
case $run in
  J) ms=H6.ms; opts=(-weight briggs 0 -mgain 0.9 -channels-out 3 -join-channels -fit-spectral-pol 2 -auto-mask 6 -auto-threshold 0.5);;
  P) ms=H6.ms; opts=(-weight briggs 0 -mgain 0.9 -auto-mask 6 -auto-threshold 0.5);;
  M) ms=H4.ms; opts=(-weight briggs 0.5 -mgain 0.8 -multiscale -auto-mask 6 -auto-threshold 1);;
esac
m=(); [ "$mode" != none ] && m=(-major-iteration-mode "$mode"); [ -n "${FMASK:-}" ] && m+=(-fits-mask "$FMASK")
out=out/$run-$imager-$mode${NMITER:+-n$NMITER}${FMASK:+-fm}${WTAG:-}; rm -rf "$out"; mkdir -p "$out"
case $imager in
  gem) bin=${GEM:-/home/user/541-target/release/gemclean}; extra=(-wgridder-accuracy 1e-6 ${GEXTRA:-});;
  gemmain) bin=/home/user/541-main-target/release/gemclean; extra=(-wgridder-accuracy 1e-6);;
  wsc) bin=/home/user/wsc/src37/wsclean-v3.7/build2/wsclean; extra=(-gridder wgridder -no-min-grid-resolution -wgridder-accuracy 1e-6 ${WEXTRA:-});;
esac
SECONDS=0
OPENBLAS_NUM_THREADS=1 LD_LIBRARY_PATH=/home/user/wsc/env/lib "$bin" -name "$out/img" "${common[@]}" "${opts[@]}" "${m[@]}" "${extra[@]}" "$ms" > "$out/log.txt" 2>&1
echo "$SECONDS" > "$out/seconds"
echo "$run $imager $mode ${SECONDS}s"
