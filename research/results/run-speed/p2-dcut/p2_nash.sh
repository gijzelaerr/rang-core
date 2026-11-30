#!/bin/bash
# run-speed P2 on the D imaging cut: gemclean at D's image settings
# (6,144² at 3", 8 channels out from 1,024, joined, 2-term fit, multiscale,
# auto-mask 5, auto-threshold 3, mgain 0.9), two major cycles, without (ref,
# run-speed-gem d49144cc) and with P2 (run-speed-p2); tolerance of section 7.
set -eu
ROOT=~/rang-data/outputs/20261130-run-speed
OUT=$ROOT/p2-img
mkdir -p $OUT
for wt in run-speed-gem run-speed-p2; do
  (cd ~/Worktrees/rang/$wt/core && cargo build --release --bin gemclean > $OUT/build-$wt.log 2>&1)
done
ARGS="-size 6144 6144 -scale 3asec -weight briggs 0.5 -niter 1000000 -mgain 0.9 -auto-threshold 3.0
 -wgridder-accuracy 0.0001 -average-channels 4 -channels-out 8 -join-channels -fit-spectral-pol 2
 -auto-mask 5.0 -multiscale -data-column DATA -field 3 -unit-weights -no-update-model-required
 -nmiter 2 -j 8 -multiscale-cache-gb 16"
for wt in run-speed-gem run-speed-p2; do
  mkdir -p $OUT/$wt
  echo "$(date -Is) START $wt" >> $OUT/steps.log
  /usr/bin/time -v -o $OUT/$wt/time.txt ~/Worktrees/rang/$wt/core/target/release/gemclean \
    -name $OUT/$wt/img $ARGS $ROOT/imgcut/img.ms > $OUT/$wt/log.txt 2>&1
  echo "$(date -Is) END $wt rc=$?" >> $OUT/steps.log
done
