#!/bin/bash
# Section 5 of research/msv4-image.md: readers P and R on the two bench stores, 3 rounds interleaved.
set -u
ROOT=D:/rang/outputs/20261130-msv4-image
PY=C:/Users/gijsm/Worktrees/rang/msv4-image/.venv/Scripts/python.exe
H=C:/Users/gijsm/Worktrees/rang/msv4-image/research/results/msv4-image/msv4_image.py
R=C:/Users/gijsm/Build/tmp/20261130-rang-zarrs/target/release/rang-zarrs-bench.exe
export RAYON_NUM_THREADS=4 BLOSC_NTHREADS=4
for round in 1 2 3; do
  for arm in xradio xms-auto; do
    store=$ROOT/bench/$arm-bench.ps.zarr
    if [ $arm = xradio ]; then part=1672727931_sdp_l0_scan_9_0; else part=1672727931_sdp_l0_scan_9_partition_000; fi
    echo "P $arm $round $($PY $H bench $ROOT $store P-$arm-$round 2>/dev/null | tail -1)"
    echo "R $arm $round $($R $store $part VISIBILITY WEIGHT 2048)"
  done
done
