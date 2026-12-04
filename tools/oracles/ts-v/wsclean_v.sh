#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# TS-V oracle (research/ts-v-62.md, section 3): WSClean 3.7 Stokes V dirty
# images per interval (GROUPS = 1, gates V1 and V2c) or per interval and
# channel group (GROUPS > 1, gate D2) of RESIDUAL_DATA. Runs on the WSL host,
# inside rang-wsclean-native:3.7, no network, on an MS already on ext4 (the
# FLAG_ROW-folded copy of tools/oracles/ts-p1/fold_flagrow.sh); the MS is
# read, not copied.
#
#   bash wsclean_v.sh MS OUTDIR FIELD INTERVALS GROUPS SIZE SCALE [THREADS]
#
# OUTDIR gets w-tNNNN-dirty.fits (GROUPS = 1) or w-tNNNN-GGGG-dirty.fits,
# wsclean.log and timing.txt ("wall_s max_rss_kb exit"). The -image.fits
# copies (equal to the dirty images at -niter 0) are deleted as they appear
# when GROUPS = 1 and after the run otherwise.
set -euo pipefail
ms=$(realpath "$1"); out=$(realpath -m "$2"); field=$3; intervals=$4; groups=$5
size=$6; scale=$7; threads=${8:-4}
mkdir -p "$out"
msdir=$(dirname "$ms")
chan=()
if [ "$groups" -gt 1 ]; then chan=(-channels-out "$groups"); fi
rm -f "$out/.done"
trap 'touch "$out/.done"' EXIT
if [ "$groups" -eq 1 ]; then
  ( while [ ! -e "$out/.done" ]; do rm -f "$out"/w-t*-image.fits; sleep 5; done ) &
fi
docker run --rm --user "$(id -u):$(id -g)" --network none -e HOME=/tmp \
  -e OMP_NUM_THREADS="$threads" -v "$out:$out" -v "$msdir:$msdir" -w "$out" \
  rang-wsclean-native:3.7 \
  /usr/bin/time -f "%e %M %x" -o "$out/timing.txt" \
  wsclean -gridder wgridder -wgridder-accuracy 1e-6 -no-min-grid-resolution \
  -size "$size" "$size" -scale "$scale" -weight natural -pol V -niter 0 \
  -intervals-out "$intervals" "${chan[@]}" -field "$field" \
  -data-column RESIDUAL_DATA -no-update-model-required -j "$threads" \
  -name "$out/w" "$ms" > "$out/wsclean.log" 2>&1
rm -f "$out"/w-t*-image.fits
cat "$out/timing.txt"
