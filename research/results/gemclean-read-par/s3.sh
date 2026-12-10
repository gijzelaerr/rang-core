#!/bin/bash
# SPDX-License-Identifier: MIT
# gemclean-read-par (issue #440) on glacier: S3 identity, main against the
# branch. A replay reads no MS, so each arm makes its own dump from s3.ms
# (the read under test), the dumps and the dump run's images are hashed, and
# then each arm replays its own dump (the settings of
# research/results/multiscale-mask-rows/s3.sh, -auto-mask 5, f32).
# Usage: s3.sh <main.exe> <branch.exe> <scratch>
set -e
MAIN=$1
BRANCH=$2
SCR=$3
J=${J:-8}
SCALES=0,21.602083646195844,43.20416729239169,86.40833458478338,172.81666916956675,345.6333383391335,691.266676678267,1382.533353356534
CLEAN="-mgain 0.9 -auto-threshold 3 -join-channels -fit-spectral-pol 2 -multiscale -multiscale-cache-gb 30"
for a in main branch; do
  gem=$MAIN; [ $a = branch ] && gem=$BRANCH
  d=$SCR/$a; rm -rf $d; mkdir -p $d/dump
  s=$(date +%s.%N)
  $gem -name $d/dump/img -size 4096 4096 -scale 1asec -weight briggs 0.5 -niter 1 -nmiter 1 \
     $CLEAN -channels-out 4 -j $J -no-update-model-required -replay-dump $d/dump/replay \
     D:/rang/data/20261102-gemclean-bench-sims/s3.ms > $d/dump.txt 2>&1
  echo "WALL $(awk "BEGIN{print $(date +%s.%N) - $s}") $a dump"
  (cd $d/dump && sha256sum *.fits replay/*.fits > ../dump.sha256)
  $gem -name $d/run -size 4096 4096 -scale 1asec -channels-out 4 -niter 1000000 -nmiter 3 $CLEAN \
    -multiscale-scales $SCALES -auto-mask 5 -j $J -replay $d/dump/replay > $d/replay.txt 2>&1
  (cd $d && sha256sum run*.fits > replay.sha256)
done
cmp $SCR/main/dump.sha256 $SCR/branch/dump.sha256 && echo "dump: identical ($(wc -l < $SCR/main/dump.sha256) files)"
cmp $SCR/main/replay.sha256 $SCR/branch/replay.sha256 && echo "replay: identical ($(wc -l < $SCR/main/replay.sha256) files)"
