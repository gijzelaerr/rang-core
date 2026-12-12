#!/bin/sh
# Issue #478: interleaved timing of b478.py, main's tree against the branch's.
#   sh run478.sh BUILD_DIR BRANCH_CHECKOUT PYTHON LIMIT_GB ROUNDS [Df|B ...]
# BUILD_DIR holds w3.ms, tables/ (b478.py setup) and main/python (main's tree
# with the same extension). Appends one JSON line per run to BUILD_DIR/t478.log.
B=$1; W=$2; V=$3; L=$4; N=$5; shift 5
export RAYON_NUM_THREADS=4 OMP_NUM_THREADS=4
i=0
while [ $i -lt $N ]; do
  for arm in main branch; do
    if [ $arm = main ]; then P=$B/main/python; else P=$W/python; fi
    printf '%s %s ' "$(date +%H:%M:%S)" $arm >> $B/t478.log
    PYTHONPATH=$P $V $W/research/results/df-chunks-478/b478.py run $B/w3.ms $B/tables $L "$@" 2>&1 | tail -1 >> $B/t478.log
  done
  i=$((i + 1))
done
