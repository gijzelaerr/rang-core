#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# #430 dual-mask cut: image MS with GeMClean in MODE (dual|single|grow) and SHAPE (P|J).
# grow = dual with the diagnostic RANG_DIAG_GROW_MASK=1 (branch dual-mask-430 only).
set -euo pipefail
ms=$1 shape=$2 mode=$3
bin=${GEM:-/home/user/rang-core/core/target/release/gemclean}
common=(-size 1024 1024 -scale 1.5asec -niter 1000000 -gain 0.1 -nmiter 1000 -pol I -data-column DATA
        -no-update-model-required -j 4 -weight briggs 0 -mgain ${MGAIN:-0.9} -auto-mask 6 -auto-threshold 0.5
        -wgridder-accuracy 1e-6)
case $shape in
  P) opts=();;
  J) opts=(-channels-out 3 -join-channels -fit-spectral-pol 2);;
esac
case $mode in
  dual) m=(); env=();;
  single) m=(-major-iteration-mode single); env=();;
  grow) m=(); env=(RANG_DIAG_GROW_MASK=1);;
esac
out=out/$shape-$mode${MGAIN:+-g$MGAIN}; rm -rf "$out"; mkdir -p "$out"
SECONDS=0
env "${env[@]}" "$bin" -name "$out/img" "${common[@]}" "${opts[@]}" "${m[@]}" "$ms" > "$out/log.txt" 2>&1
echo "$shape $mode ${SECONDS}s"
