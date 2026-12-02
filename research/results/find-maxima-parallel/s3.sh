#!/bin/bash
# find-maxima-parallel: S3 replay, main against branch (research/find-maxima-parallel.md).
# Phases: dump | time | ident | mask | hash. Run time, ident and mask under one exclusive heavy_lock hold.
set -e
SCR=D:/rang/tmp/20261202-findmax
MAIN=C:/Users/gijsm/Worktrees/rang/findmax-base/core/target/release/gemclean.exe
BRANCH=C:/Users/gijsm/Worktrees/rang/find-maxima-parallel/core/target/release/gemclean.exe
SCALES=0,21.602083646195844,43.20416729239169,86.40833458478338,172.81666916956675,345.6333383391335,691.266676678267,1382.533353356534
CLEAN="-mgain 0.9 -auto-threshold 3 -join-channels -fit-spectral-pol 2 -multiscale -multiscale-cache-gb 30"
one() { # $1 arm (main|branch) $2 path (def|fou) $3 threads $4 rep $5 nmiter $6.. extra options
  local gem=$MAIN; [ "$1" = branch ] && gem=$BRANCH
  local opt=""; [ "$2" = fou ] && opt="-multiscale-fourier-resync"
  local d=$SCR/runs/$1-$2-j$3-n$5-r$4; mkdir -p $d
  local a=$1 p=$2 j=$3 r=$4 n=$5; shift 5
  local s=$(date +%s.%N)
  $gem -name $d/run -size 4096 4096 -scale 1asec -channels-out 4 -niter 1000000 -nmiter $n $CLEAN \
    -multiscale-scales $SCALES $opt "$@" -j $j -replay $SCR/dump/replay > $d/out.txt 2>&1
  echo "WALL $(awk "BEGIN{print $(date +%s.%N) - $s}") $a $p j$j n$n r$r $*"
}
case "$1" in
dump)
  mkdir -p $SCR/dump
  s=$(date +%s.%N)
  $MAIN -name $SCR/dump/img -size 4096 4096 -scale 1asec -weight briggs 0.5 -niter 1 -nmiter 1 \
     $CLEAN -channels-out 4 -j 8 -no-update-model-required -replay-dump $SCR/dump/replay \
     D:/rang/data/20261102-gemclean-bench-sims/s3.ms
  echo "WALL $(awk "BEGIN{print $(date +%s.%N) - $s}") dump" ;;
time)
  # 16 threads, cycle 1 and the whole run (3 cycles), arms interleaved, two runs each.
  for r in 1 2; do for n in 1 3; do for p in def fou; do for a in main branch; do
    one $a $p 16 $r $n
  done; done; done; done ;;
ident)
  # Byte-identity at 1, 4 and 8 threads, 1 and 3 cycles, once per arm.
  for j in 8 4 1; do for n in 1 3; do for p in def fou; do for a in main branch; do
    one $a $p $j 1 $n
  done; done; done; done ;;
mask)
  # The masked path (scale masks, sub-minor loops ended by ties): -auto-mask 5, 3 cycles.
  for p in def fou; do for a in main branch; do one $a $p 16 m 3 -auto-mask 5; done; done ;;
hash)
  cd $SCR/runs && for d in *; do echo "$d $(cat $d/*.fits | sha256sum | cut -c1-16)"; done ;;
esac
