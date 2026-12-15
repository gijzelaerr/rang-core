#!/bin/bash
# SPDX-License-Identifier: MIT
# Issue #167 arm W (research/pb-alpha-167.md section 6), from WSL on glacier:
#   bash w167.sh SEED ARM THREADS
# WSClean 3.8 + EveryBeam 0.9.1 with section 3's argv and -apply-primary-beam on a
# WSL ext4 copy of D:/rang/outputs/20261216-host167/sSEED.ms; products to .../W/.
set -u
seed=$1 arm=$2 j=$3
W=$HOME/rang-scratch/20261216-host167
D=/mnt/d/rang/outputs/20261216-host167
mkdir -p "$W/W" "$D/W"
[ -d "$W/s$seed.ms" ] || cp -r "$D/s$seed.ms" "$W/"
extra=""; [ "$arm" = B ] && extra="-fit-spectral-pol 4"
s=$(date +%s.%N)
docker run --rm --network none --user $(id -u):$(id -g) -e HOME=/tmp --tmpfs /tmp -v "$W:/w" -w /w \
  rang-wsclean-everybeam:3.8-0.9.1 wsclean -j "$j" -name "W/s$seed-$arm" -size 1200 1200 -scale 8asec \
  -taper-gaussian 30asec -weight briggs 0 -channels-out 8 -join-channels -niter 20000 \
  -mgain 0.9 -auto-threshold 3 -data-column DATA $extra -apply-primary-beam "s$seed.ms"
rc=$?
echo "s$seed-$arm rc=$rc wall $(echo "$(date +%s.%N) - $s" | bc) s"
cp "$W/W/s$seed-$arm"-* "$D/W/"
exit $rc
