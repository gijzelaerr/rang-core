#!/bin/bash
# SPDX-License-Identifier: MIT
# wide.sh: the arms of research/wide-mask.md on nash, on the MS copy that holds
# arm B's calibrated data. M0 is arm B's final image (same command, data and
# binary). One 8-slot job at a time.
set -u
source ~/.rang-env.sh
cd ~/rang-data/outputs/20261206-imager-next || exit 1
W=~/Worktrees/rang/selfcal-speed
PY=$W/.venv/bin/python
M0=run-B/selfcal/ESO137-001/final/image-MFS-image.fits
mkdir -p wide logs
if [ ! -f wide/m2.fits ]; then
  $W/.venv/bin/rang-core mask $M0 -t 4 --dilate 2 --fill-holes -o wide/m1.fits || exit 1
  $PY smooth.py $M0 wide/smooth30.fits 30 || exit 1
  $W/.venv/bin/rang-core mask wide/smooth30.fits -t 4 -b 400 -o wide/wide.fits || exit 1
  $W/.venv/bin/rang-core mask -m wide/m1.fits --merge wide/wide.fits -o wide/m2.fits || exit 1
fi
nice -n 19 ionice -c3 find eso137-lband-B.ms -type f -exec cat {} + > /dev/null
arm() {
  name=$1; shift
  [ -f logs/wide-$name.done ] && return
  mkdir -p wide/$name
  date -Is > logs/wide-$name.start
  nice -n 19 ionice -c3 python3 ~/Github/rang/tools/heavy_lock.py run --slots 8 --mem 48 -- \
    /usr/bin/time -v -o logs/wide-$name.time $PY -m rang.gemclean -name wide/$name/image \
    -size 4800 4800 -scale 1.5asec -weight briggs -0.5 -niter 3000000 -mgain 0.8 -nmiter 25 \
    -auto-threshold 1.0 -wgridder-accuracy 0.0001 -channels-out 6 -join-channels \
    -fit-spectral-pol 3 "$@" -multiscale -data-column CORRECTED_DATA -field 1 -scans 9,10,11 \
    -unit-weights -no-update-model-required -memory-limit 31 \
    /home/gijs/rang-data/outputs/20261206-imager-next/eso137-lband-B.ms > logs/wide-$name.log 2>&1
  echo "exit $? $(date -Is)" > logs/wide-$name.done
}
arm M1 -fits-mask wide/m1.fits
arm M2 -fits-mask wide/m2.fits -fits-mask-scales
arm M3 -fits-mask wide/m2.fits
arm M4 -auto-mask 4.0 -no-negative
date -Is > logs/wide-all.done
