#!/bin/bash
# P11 stage 0 driver (research/p11-parallel-deconv.md section 4). Phases: dump | serial | split | par
set -e
SCR=D:/rang/tmp/20261201-p11
GEM=C:/Users/gijsm/Worktrees/rang/p11-parallel-deconv/core/target/release/gemclean.exe
PY=C:/Users/gijsm/Github/rang/.venv/Scripts/python.exe
S0=C:/Users/gijsm/Worktrees/rang/p11-parallel-deconv/research/results/p11-parallel-deconv/stage0.py
CLEAN="-mgain 0.9 -auto-threshold 3 -join-channels -fit-spectral-pol 2 -multiscale -multiscale-cache-gb 30"
t() { local s=$(date +%s.%N); "$@"; echo "WALL $(awk "BEGIN{print $(date +%s.%N) - $s}") :: $*" ; }
case "$1" in
dump)
  mkdir -p $SCR/dump
  t $GEM -name $SCR/dump/img -size 4096 4096 -scale 1asec -weight briggs 0.5 -niter 1 -nmiter 1 \
     $CLEAN -channels-out 4 -j 8 -no-update-model-required -replay-dump $SCR/dump/replay \
     D:/rang/data/20261102-gemclean-bench-sims/s3.ms ;;
serial)   # $2 label, $3 scales (comma list) or empty
  mkdir -p $SCR/ser-$2
  SC=""; [ -n "$3" ] && SC="-multiscale-scales $3"
  t $GEM -name $SCR/ser-$2/run -size 4096 4096 -scale 1asec -channels-out 4 -niter 1000000 -nmiter ${NMITER:-1} $CLEAN $SC -j 16 -replay $SCR/${DUMP:-dump}/replay > $SCR/ser-$2/out.txt 2>&1
  tail -3 $SCR/ser-$2/out.txt ;;
split)    # $2 maxsize
  t $PY $S0 split $SCR/dump/replay $SCR/par$2 --maxsize $2 ;;
par)      # $2 maxsize, $3 threads per box, $4 level, $5 scales, $6 cache GB per box
  D=$SCR/par$2; s=$(date +%s.%N)
  for b in $D/box*; do
    ( $GEM -name $b/run -size $7 $7 -scale 1asec -channels-out 4 -niter 1000000 -nmiter 1 -mgain 0.9 -threshold $4 -join-channels -fit-spectral-pol 2 \
        -multiscale -multiscale-cache-gb $6 -multiscale-scales $5 -fits-mask $b/mask.fits -j $3 \
        -replay $b > $b/out.txt 2>&1; echo "BOX $b rc $? $(awk "BEGIN{print $(date +%s.%N) - $s}")" ) &
  done
  wait
  echo "WALL-PAR $(awk "BEGIN{print $(date +%s.%N) - $s}")" ;;
esac
