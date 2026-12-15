#!/bin/sh
# SPDX-License-Identifier: MIT
# Issue #377: the eight imaging arms on MS into OUT (research/tclean-xcheck-377.md).
#   RANG_PY=<python with rang> CASA_PY=<casa python> run377.sh MS OUT
set -eu
MS=$(realpath "$1"); OUT=$2; HERE=$(dirname "$(realpath "$0")")
mkdir -p "$OUT"; cd "$OUT"
for wt in natural briggs; do
  W="-weight natural"; [ $wt = briggs ] && W="-weight briggs 0"
  "$RANG_PY" -m rang.gemclean -name g-$wt-w -size 512 512 -scale 2asec $W \
    -niter 0 -data-column DATA -field 3 -no-update-model-required "$MS" > g-$wt-w.log 2>&1
  "$RANG_PY" -m rang.gemclean -name g-$wt-now -size 512 512 -scale 2asec $W \
    -niter 0 -data-column DATA -field 3 -no-update-model-required -no-wgridding "$MS" > g-$wt-now.log 2>&1
  for gr in standard wproject; do
    "$CASA_PY" "$HERE/tc377.py" "$MS" t-$wt-$gr $wt 0 $gr > t-$wt-$gr.log 2>&1
  done
done
