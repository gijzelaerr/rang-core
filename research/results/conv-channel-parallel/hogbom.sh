#!/bin/bash
# conv-channel-parallel: the joined Hogbom path (no -multiscale) shares the Convolver code;
# main against branch on the S3 replay dump, byte-identity only (research/conv-channel-parallel.md 4.3).
SCR=D:/rang/tmp/20261202-convpar
MAIN=C:/Users/gijsm/Worktrees/rang/convpar-base/core/target/release/gemclean.exe
BRANCH=C:/Users/gijsm/Worktrees/rang/conv-channel-parallel/core/target/release/gemclean.exe
for a in main branch; do
  gem=$MAIN; [ $a = branch ] && gem=$BRANCH
  d=$SCR/hogbom/$a; mkdir -p $d
  $gem -name $d/run -size 4096 4096 -scale 1asec -channels-out 4 -niter 20000 -nmiter 2 -mgain 0.9 \
    -auto-threshold 3 -join-channels -fit-spectral-pol 2 -j 8 -replay $SCR/dump/replay > $d/out.txt 2>&1
  echo "$a rc=$? $(cat $d/*.fits | sha256sum | cut -c1-16) $(grep -E 'resyncs|replay:' $d/out.txt | tr '\n' ' ')"
done
