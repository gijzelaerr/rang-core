#!/bin/bash
# SPDX-License-Identifier: MIT
# multiscale-mask-scale-skip (issue #432): S3 replay (the settings of
# research/results/multiscale-mask-rows/s3.sh). Phases: dump | measure | suite.
# measure: main's code with a count of the active shaped scales whose mask
# has no pixel inside the border, per find_maxima group, and their seconds
# (RANG_MEASURE_EMPTY_FILE; an uncommitted patch). suite: main against the
# branch, arms interleaved. A run's FITS are hashed into fits.sha256 and
# deleted. The binaries are copies of each checkout's
# core/target/release/gemclean.exe (cargo build --release).
set -e
SCR=D:/rang/tmp/20261209-mask-scale-skip
J=${J:-8}
SCALES=0,21.602083646195844,43.20416729239169,86.40833458478338,172.81666916956675,345.6333383391335,691.266676678267,1382.533353356534
CLEAN="-mgain 0.9 -auto-threshold 3 -join-channels -fit-spectral-pol 2 -multiscale -multiscale-cache-gb 30"
one() { # $1 arm (measure|main|branch) $2 tag $3 rep $4.. extra options
  local gem=$SCR/bin/$1.exe
  local d=$SCR/${RUNS:-runs}/$1-$2-$3; mkdir -p $d
  local a=$1 t=$2 r=$3; shift 3
  [ $a = measure ] && export RANG_MEASURE_EMPTY_FILE=$d/empty.txt && rm -f $d/empty.txt
  local s=$(date +%s.%N)
  $gem -name $d/run -size 4096 4096 -scale 1asec -channels-out 4 -niter 1000000 -nmiter 3 $CLEAN \
    -multiscale-scales $SCALES "$@" -j $J -replay $SCR/dump/replay > $d/out.txt 2>&1
  echo "WALL $(awk "BEGIN{print $(date +%s.%N) - $s}") $a $t $r $*"
  unset RANG_MEASURE_EMPTY_FILE
  (cd $d && sha256sum *.fits > fits.sha256 && rm -f *.fits)
}
M=$SCR/mask.fits
case "$1" in
dump)
  mkdir -p $SCR/dump
  s=$(date +%s.%N)
  $SCR/bin/main.exe -name $SCR/dump/img -size 4096 4096 -scale 1asec -weight briggs 0.5 -niter 1 -nmiter 1 \
     $CLEAN -channels-out 4 -j $J -no-update-model-required -replay-dump $SCR/dump/replay \
     D:/rang/data/20261102-gemclean-bench-sims/s3.ms
  echo "WALL $(awk "BEGIN{print $(date +%s.%N) - $s}") dump" ;;
measure)
  one measure automask r1 -auto-mask 5
  one measure fmaskscales r1 -fits-mask $M -fits-mask-scales
  one measure fmaskscales-automask r1 -fits-mask $M -fits-mask-scales -auto-mask 5
  one measure fmask-automask r1 -fits-mask $M -auto-mask 5 ;;
ab)
  # The one arm whose empty scales passed 5 % of the summed per-scale
  # seconds: main against the branch, three runs each, the order alternating.
  for r in r1 r2 r3; do
    arms="main branch"; [ $r = r2 ] && arms="branch main"
    for a in $arms; do one $a automask $r -auto-mask 5; done
  done ;;
suite)
  for r in r1 r2; do
    arms="main branch"; [ $r = r2 ] && arms="branch main"
    for a in $arms; do
      one $a automask $r -auto-mask 5
      one $a fmaskscales $r -fits-mask $M -fits-mask-scales
      one $a fmaskscales-automask $r -fits-mask $M -fits-mask-scales -auto-mask 5
      one $a fmask-automask $r -fits-mask $M -auto-mask 5
    done
  done
  for a in main branch; do
    one $a nomask r1
    one $a fmask r1 -fits-mask $M
    one $a automask-f64 r1 -auto-mask 5 -multiscale-double
    one $a fmaskscales-f64 r1 -fits-mask $M -fits-mask-scales -multiscale-double
    one $a automask-nofou r1 -auto-mask 5 -no-multiscale-fourier-resync
  done ;;
esac
