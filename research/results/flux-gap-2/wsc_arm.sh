#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# flux-gap-2: one WSClean arm on the run root's copy of O-ws's run MS (ows.ms),
# with oracle_arm.sh's image-3 argv (research/results/selfcal-caracal-65/) and
# the arm's padding and gridder. Run inside a heavy_lock hold.
#   wsc_arm.sh NAME PADDING GRIDDER(o|wg|ws) NITER THREADS
# GRIDDER o: oracle_arm.sh's own flags (-nwlayers-factor 3, which WSClean 3.7's
# default gridder, wgridder, ignores); wg: -use-wgridder -wgridder-accuracy 1e-4
# (the defaults, said explicitly); ws: -gridder wstacking -wstack-nwlayers-factor 3.
# -no-update-model-required and a per-arm -temp-dir so that arms can share the MS.
set -euo pipefail
R=${RUN_ROOT:-$HOME/rang-data/outputs/20261209-flux-gap-2}
CASA=${SIF:-$HOME/rang-data/oracle-images/rang-o-casa_6.7.6.14.sif}
name=$1 pad=$2 grid=$3 niter=$4 j=$5
out=$R/arms/$name; mkdir -p "$out/tmp"
case $grid in
  o) g=(-nwlayers-factor 3) ;;
  wg) g=(-use-wgridder -wgridder-accuracy 1e-4) ;;
  ws) g=(-gridder wstacking -wstack-nwlayers-factor 3) ;;
  *) echo "gridder o, wg or ws" >&2; exit 2 ;;
esac
echo "$CASA" > "$out/sif.txt"
cd "$out"
/usr/bin/time -v -o "$out/time.txt" apptainer exec "$CASA" wsclean \
  -name "$out/img" -field 3 -data-column CORRECTED_DATA -weight briggs 0 \
  -size 4096 4096 -padding "$pad" -scale 2asec -niter "$niter" -gain 0.1 -mgain 0.9 \
  -pol I -channels-out 3 -join-channels -auto-threshold 0.5 -auto-mask 6 \
  -fit-spectral-pol 2 -no-mfs-weighting "${g[@]}" \
  -j "$j" -abs-mem 100 -parallel-gridding 1 -no-update-model-required -temp-dir "$out/tmp" \
  "$R/ows.ms" > "$out/wsclean.log" 2>&1
rm -rf "$out/tmp"
echo "$name done"
