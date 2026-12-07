#!/bin/bash
# SPDX-License-Identifier: MIT
# find-maxima-parallel on the f32 minor loop (2026-12-06): S3 replay, main against
# branch, both precisions, both resyncs (research/find-maxima-parallel.md, section 7).
# Phases: dump | ident <threads> | extra. Each phase under one heavy_lock hold of <threads>
# slots (extra: 16). A run's FITS are hashed into fits.sha256 and deleted. The binaries are
# copies of each worktree's core/target/release/gemclean.exe (cargo +1.93 build --release),
# so a check that rebuilds a target directory cannot change them under the runs.
set -e
SCR=D:/rang/tmp/20261206-findmax
MAIN=$SCR/bin/main.exe
BRANCH=$SCR/bin/branch.exe
SCALES=0,21.602083646195844,43.20416729239169,86.40833458478338,172.81666916956675,345.6333383391335,691.266676678267,1382.533353356534
CLEAN="-mgain 0.9 -auto-threshold 3 -join-channels -fit-spectral-pol 2 -multiscale -multiscale-cache-gb 30"
one() { # $1 arm (main|branch) $2 resync (def|nofou) $3 precision (f32|f64) $4 threads $5 tag $6 nmiter $7.. extra options
  local gem=$MAIN; [ "$1" = branch ] && gem=$BRANCH
  local opt=""; [ "$2" = nofou ] && opt="-no-multiscale-fourier-resync"
  [ "$3" = f64 ] && opt="$opt -multiscale-double"
  local d=$SCR/runs/$1-$2-$3-j$4-n$6-$5; mkdir -p $d
  local a=$1 p=$2 q=$3 j=$4 r=$5 n=$6; shift 6
  local s=$(date +%s.%N)
  $gem -name $d/run -size 4096 4096 -scale 1asec -channels-out 4 -niter 1000000 -nmiter $n $CLEAN \
    -multiscale-scales $SCALES $opt "$@" -j $j -replay $SCR/dump/replay > $d/out.txt 2>&1
  echo "WALL $(awk "BEGIN{print $(date +%s.%N) - $s}") $a $p $q j$j n$n $r $*"
  (cd $d && sha256sum *.fits > fits.sha256 && rm -f *.fits)
}
case "$1" in
dump)
  mkdir -p $SCR/dump
  s=$(date +%s.%N)
  $MAIN -name $SCR/dump/img -size 4096 4096 -scale 1asec -weight briggs 0.5 -niter 1 -nmiter 1 \
     $CLEAN -channels-out 4 -j 8 -no-update-model-required -replay-dump $SCR/dump/replay \
     D:/rang/data/20261102-gemclean-bench-sims/s3.ms
  echo "WALL $(awk "BEGIN{print $(date +%s.%N) - $s}") dump" ;;
ident)
  # 1 and 3 cycles, both resyncs, both precisions, arms interleaved.
  j=$2
  for n in 1 3; do for p in def nofou; do for q in f32 f64; do for a in main branch; do
    one $a $p $q $j r1 $n
  done; done; done; done ;;
extra)
  # 16 threads, 3 cycles. The masked path (-auto-mask 5), and a memory limit, under
  # which find_maxima takes as many scales at once as the budget holds.
  for p in def nofou; do for q in f32 f64; do for a in main branch; do
    one $a $p $q 16 mask 3 -auto-mask 5
  done; done; done
  # A FITS mask (mask.py: a disc of 1,000 pixels), alone and bounding the scales.
  for q in f32 f64; do for a in main branch; do
    one $a def $q 16 fmask 3 -fits-mask $SCR/mask.fits
    one $a def $q 16 fmaskscales 3 -fits-mask $SCR/mask.fits -fits-mask-scales
  done; done
  for l in 14.5 20; do for q in f32 f64; do for a in main branch; do
    one $a def $q 16 lim$l 3 -memory-limit $l
  done; done; done ;;
esac
