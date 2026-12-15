#!/bin/bash
# SPDX-License-Identifier: MIT
# Issue #185, A1: sband185.py (Linux rang wheel from main, in the Tricolour
# oracle image) on every scan of the regenerated m32, from WSL on glacier.
set -u
W=$HOME/rang-scratch/20261216-host185-a1
D=/mnt/d/rang/outputs/20261216-host185-a1
mkdir -p $D/linux
for s in $(seq 1 23); do
  docker run --rm --network none --user $(id -u):$(id -g) -e HOME=/tmp -e NUMBA_CACHE_DIR=/tmp/numba \
    -e PYTHONPATH=/w/rangpkg -e RAYON_NUM_THREADS=8 -v $W:/w -v $D:/d -w /d rang-tricolour:0.2.1-e1 \
    python /d/sband185.py /d/data/a1-full-m32.ms $s /d/strategy.yaml /d/linux/scan$s.json --block 2016 --threads 8 \
    > $D/linux/scan$s.log 2>&1
  echo "scan $s rc=$? $(tail -1 $D/linux/scan$s.log)"
done
