#!/bin/bash
# SPDX-License-Identifier: MIT
# multiscale-mask-rows (issue #412): S3 replay, main against the branch, arms
# interleaved run by run in one invocation (the settings of
# research/find-maxima-parallel.md, sections 4.1 and 7). Phases: dump | suite.
# A run's FITS are hashed into fits.sha256 and deleted. The binaries are copies
# of each checkout's core/target/release/gemclean.exe (cargo build --release).
set -e
SCR=D:/rang/tmp/20261209-mask-rows
MAIN=$SCR/bin/main.exe
BRANCH=$SCR/bin/branch.exe
J=${J:-8}
SCALES=0,21.602083646195844,43.20416729239169,86.40833458478338,172.81666916956675,345.6333383391335,691.266676678267,1382.533353356534
CLEAN="-mgain 0.9 -auto-threshold 3 -join-channels -fit-spectral-pol 2 -multiscale -multiscale-cache-gb 30"
one() { # $1 arm (main|branch) $2 resync (def|nofou) $3 precision (f32|f64) $4 tag $5 rep $6.. extra options
  local gem=$MAIN; [ "$1" = branch ] && gem=$BRANCH
  local opt=""; [ "$2" = nofou ] && opt="-no-multiscale-fourier-resync"
  [ "$3" = f64 ] && opt="$opt -multiscale-double"
  local d=$SCR/${RUNS:-runs}/$1-$2-$3-$4-$5; mkdir -p $d
  local a=$1 p=$2 q=$3 t=$4 r=$5; shift 5
  local s=$(date +%s.%N)
  $gem -name $d/run -size 4096 4096 -scale 1asec -channels-out 4 -niter 1000000 -nmiter 3 $CLEAN \
    -multiscale-scales $SCALES $opt "$@" -j $J -replay $SCR/dump/replay > $d/out.txt 2>&1
  echo "WALL $(awk "BEGIN{print $(date +%s.%N) - $s}") $a $p $q $t $r $*"
  (cd $d && sha256sum *.fits > fits.sha256 && rm -f *.fits)
}
case "$1" in
dump)
  mkdir -p $SCR/dump
  s=$(date +%s.%N)
  $MAIN -name $SCR/dump/img -size 4096 4096 -scale 1asec -weight briggs 0.5 -niter 1 -nmiter 1 \
     $CLEAN -channels-out 4 -j $J -no-update-model-required -replay-dump $SCR/dump/replay \
     D:/rang/data/20261102-gemclean-bench-sims/s3.ms
  echo "WALL $(awk "BEGIN{print $(date +%s.%N) - $s}") dump" ;;
suite)
  # 3 cycles each: no mask, the automatic mask (-auto-mask 5), a FITS mask
  # (mask.py of find-maxima-parallel: a disc of radius 1,000 pixels), alone and
  # bounding the scales; both resyncs and precisions where they apply.
  for p in def nofou; do for q in f32 f64; do
    for a in main branch; do one $a $p $q nomask r1; done
    for a in main branch; do one $a $p $q automask r1 -auto-mask 5; done
  done; done
  for q in f32 f64; do for a in main branch; do
    one $a def $q fmask r1 -fits-mask $SCR/mask.fits
    one $a def $q fmaskscales r1 -fits-mask $SCR/mask.fits -fits-mask-scales
  done; done
  # More runs of the default path (Fourier resync, f32) for the timings, the
  # arm order alternating.
  for r in r2 r3; do for t in nomask automask fmaskscales fmask; do
    [ $t = fmask ] && [ $r = r3 ] && continue
    arms="main branch"; [ $r = r3 ] && arms="branch main"
    for a in $arms; do
      case $t in
        nomask) one $a def f32 $t $r ;;
        automask) one $a def f32 $t $r -auto-mask 5 ;;
        fmaskscales) one $a def f32 $t $r -fits-mask $SCR/mask.fits -fits-mask-scales ;;
        fmask) one $a def f32 $t $r -fits-mask $SCR/mask.fits ;;
      esac
    done
  done; done ;;
esac
# f64 with the FITS mask once more, the branch first (the first suite ran main
# first both times, and the whole run, not only find_maxima, was slower second).
[ "$1" = f64fmask ] && for a in branch main; do one $a def f64 fmask r2 -fits-mask $SCR/mask.fits; done
true
