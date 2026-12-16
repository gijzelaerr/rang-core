#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# caracal-compare-430 amendment 7, reported and not gated: arm R's calibration on R0
# imaged with WSClean 3.7 single (plant/R-wsc37s-u, made by chain.sh p), against K and
# against Q (single), with post.sh's image measures (Q1 is not re-measured).
# Usage: diag.sh RUN_ROOT
set -euo pipefail
source "$(dirname "$(realpath "$0")")/../common.sh"
root=$(realpath "$1"); P=$root/post; D=$root/diag; mkdir -p "$D"
pre_D=$root/plant/R-wsc37s-u/img
kdir=$(ls -d "$root"/K/output/continuum/image_* | sort -V | tail -1)
pre_K=$(ls "$kdir"/*-MFS-image.fits | head -1); pre_K=${pre_K%-MFS-image.fits}
pre_Q=$root/Q/out/img-3
"$BPY" "$F65/flux.py" bdsf "$pre_D" "$D/cat-Rs.json"
for c in K Q; do
  pc=pre_$c
  "$PY" "$S65/score.py" final "$pre_D" "${!pc}" "$P/sources.json" "$D/final-Rs-$c.json"
  "$PY" "$F65/flux.py" pair "$pre_D" "${!pc}" "$D/final-Rs-$c.json" "$D/flux-Rs-$c.json"
  "$PY" "$F65/flux.py" bdsf-ratio "$D/flux-Rs-$c.json" "$D/cat-Rs.json" "$P/cat-$c.json" "$D/bdsf-Rs-$c.json"
  "$PY" "$CO/imgdiff.py" "$pre_D" "${!pc}" "$D/diff-Rs-$c.json"
  "$PY" "$H/bounds.py" report "$P/bounds.json" "$D" Rs "$c" "$D/report-Rs-$c.json"
done
# Control: GeMClean re-run on R's unplanted data against R's own final image.
pre_R=$(echo "$root"/R/selfcal/selfcal/*/final/*-MFS-image.fits); pre_R=${pre_R%-MFS-image.fits}
"$PY" "$CO/imgdiff.py" "$root/plant/R-gem-u/img" "$pre_R" "$D/diff-gemrerun-R.json"
