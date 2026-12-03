#!/bin/bash
# conv-channel-parallel: S3 replay, main against branch (research/conv-channel-parallel.md).
# Phases: dump | time | hash. Run `time` under one exclusive heavy_lock hold.
set -e
SCR=D:/rang/tmp/20261202-convpar
MAIN=C:/Users/gijsm/Worktrees/rang/convpar-base/core/target/release/gemclean.exe
BRANCH=C:/Users/gijsm/Worktrees/rang/conv-channel-parallel/core/target/release/gemclean.exe
SCALES=0,21.602083646195844,43.20416729239169,86.40833458478338,172.81666916956675,345.6333383391335,691.266676678267,1382.533353356534
CLEAN="-mgain 0.9 -auto-threshold 3 -join-channels -fit-spectral-pol 2 -multiscale -multiscale-cache-gb 30"
one() { # $1 arm (main|branch) $2 path (def|fou) $3 threads $4 rep $5 nmiter
  local gem=$MAIN; [ "$1" = branch ] && gem=$BRANCH
  local opt=""; [ "$2" = fou ] && opt="-multiscale-fourier-resync"
  local d=$SCR/runs/$1-$2-j$3-n$5-r$4; mkdir -p $d
  local s=$(date +%s.%N)
  $gem -name $d/run -size 4096 4096 -scale 1asec -channels-out 4 -niter 1000000 -nmiter $5 $CLEAN \
    -multiscale-scales $SCALES $opt -j $3 -replay $SCR/dump/replay > $d/out.txt 2>&1
  echo "WALL $(awk "BEGIN{print $(date +%s.%N) - $s}") $1 $2 j$3 n$5 r$4"
}
case "$1" in
dump)
  mkdir -p $SCR/dump
  $MAIN -name $SCR/dump/img -size 4096 4096 -scale 1asec -weight briggs 0.5 -niter 1 -nmiter 1 \
     $CLEAN -channels-out 4 -j 8 -no-update-model-required -replay-dump $SCR/dump/replay \
     D:/rang/data/20261102-gemclean-bench-sims/s3.ms ;;
time)
  # Cycle 1 (as p11 7.3), arms interleaved, two runs each, both resync paths.
  for r in 1 2; do for j in 16 8 4; do for p in def fou; do for a in main branch; do
    one $a $p $j $r 1
  done; done; done; done
  # One thread, and the whole run (3 cycles) at 16 threads, once per arm.
  for p in def fou; do for a in main branch; do one $a $p 1 1 1; one $a $p 16 1 3; done; done ;;
quick)
  # A diagnostic pair at 16 threads (labelled q), not part of the record.
  for p in def fou; do for a in main branch; do one $a $p 16 q 1; done; done ;;
hash)
  cd $SCR/runs && for d in *; do echo "$d $(cat $d/*.fits | sha256sum | cut -c1-16)"; done ;;
esac
