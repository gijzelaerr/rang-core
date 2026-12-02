#!/bin/bash
# SPDX-License-Identifier: MIT
# Step 1 in one exclusive hold: the S3 dump (once), then before and now.
O=/d/rang/tmp/20261202-gemmem
S=$O/scripts/measure.sh
NOW=/c/Users/gijsm/Worktrees/rang/gemclean-mem
if [ ! -e $O/dump/replay ]; then
  mkdir -p $O/dump; s=$(date +%s)
  $NOW/core/target/release/gemclean.exe -name $(cygpath -m $O/dump/img) -size 4096 4096 -scale 1asec -weight briggs 0.5 \
    -niter 1 -nmiter 1 -mgain 0.9 -auto-threshold 3 -join-channels -fit-spectral-pol 2 -multiscale -multiscale-cache-gb 30 \
    -channels-out 4 -j 8 -no-update-model-required -replay-dump $(cygpath -m $O/dump/replay) \
    D:/rang/data/20261102-gemclean-bench-sims/s3.ms > $O/dump/out.txt 2>&1
  echo "dump rc=$? wall $(( $(date +%s) - s )) s"
fi
bash $S before /c/Users/gijsm/Worktrees/rang/gemmem-before
bash $S now $NOW
