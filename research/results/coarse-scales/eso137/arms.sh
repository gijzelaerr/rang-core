#!/bin/bash
# SPDX-License-Identifier: MIT
# arms.sh (run on nash as imager-next-lattice.sh): rule 2 of research/coarse-scales.md on nash: control,
# -multiscale-lattice 13 and 6 on ESO 137-006 (arm B's calibrated data of
# research/selfcal-warm-start.md), one binary, back to back, 8 slots each.
set -u
source ~/.rang-env.sh
cd ~/rang-data/outputs/20261206-imager-next || exit 1
W=~/Worktrees/rang/selfcal-speed
until [ -f logs/build3.done ]; do sleep 30; done
grep -q "^exit 0" logs/build3.done || exit 1
mkdir -p lattice
(cd $W && git rev-parse HEAD) > lattice/commit.txt
nice -n 19 ionice -c3 find eso137-lband-B.ms -type f -exec cat {} + > /dev/null
arm() {
  name=$1; shift
  [ -f logs/lattice-$name.done ] && return
  mkdir -p lattice/$name
  date -Is > logs/lattice-$name.start
  nice -n 19 ionice -c3 python3 ~/Github/rang/tools/heavy_lock.py run --slots 8 --mem 48 -- \
    /usr/bin/time -v -o logs/lattice-$name.time $W/.venv/bin/python -m rang.gemclean -name lattice/$name/image \
    -size 4800 4800 -scale 1.5asec -weight briggs -0.5 -niter 3000000 -mgain 0.8 -nmiter 25 \
    -auto-threshold 1.0 -wgridder-accuracy 0.0001 -channels-out 6 -join-channels \
    -fit-spectral-pol 3 -auto-mask 4.0 -save-masks -multiscale "$@" -data-column CORRECTED_DATA -field 1 \
    -scans 9,10,11 -unit-weights -no-update-model-required -memory-limit 31 \
    /home/gijs/rang-data/outputs/20261206-imager-next/eso137-lband-B.ms > logs/lattice-$name.log 2>&1
  echo "exit $? $(date -Is)" > logs/lattice-$name.done
}
arm C
arm L13 -multiscale-lattice 13
arm L6 -multiscale-lattice 6
date -Is > logs/lattice-all.done
