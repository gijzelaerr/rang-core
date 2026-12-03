#!/bin/bash
GEM=C:/Users/gijsm/Worktrees/rang/p11-parallel-deconv/core/target/release/gemclean.exe
for j in 1 4 8 16; do
  mkdir -p D:/rang/tmp/20261201-p11/scal-j$j
  $GEM -name D:/rang/tmp/20261201-p11/scal-j$j/run -size 4096 4096 -scale 1asec -channels-out 4 -niter 1000000 -nmiter 1 -mgain 0.9 -auto-threshold 3 -join-channels -fit-spectral-pol 2 -multiscale -multiscale-cache-gb 30 -multiscale-scales 0,21.602083646195844,43.20416729239169,86.40833458478338,172.81666916956675,345.6333383391335,691.266676678267,1382.533353356534 -j $j -replay D:/rang/tmp/20261201-p11/dump/replay > D:/rang/tmp/20261201-p11/scal-j$j/out.txt 2>&1
done
