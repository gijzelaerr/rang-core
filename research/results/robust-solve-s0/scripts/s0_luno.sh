#!/usr/bin/env bash
# usage: s0_luno.sh 1934|1830
set -euo pipefail
S=$1
W=/mnt/c/Users/gijsm/Worktrees/rang/robust-solve-s0
RUN=$HOME/Build/tmp/20261205-robust-solve-s0
RANGPY=$HOME/Github/rang/.venv/bin/python
QCPY=$HOME/Build/tmp/20261123-dd15/venv-qc027/bin/python
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 RAYON_NUM_THREADS=4 NUMBA_NUM_THREADS=4
cd $W
mkdir -p $RUN/logs
if [ ! -f $RUN/luno-$S/cases/single-baseline-21.json ]; then
  /usr/bin/time -f "%e s %M KB" -o $RUN/logs/prep-luno-$S.time $RANGPY examples/robust_s0.py prep-luno $RUN $S > $RUN/logs/prep-luno-$S.log 2>&1
fi
/usr/bin/time -f "%e s %M KB" -o $RUN/logs/qc-luno-$S.time $QCPY examples/robust_s0.py qc $RUN luno-$S --threads 4 > $RUN/logs/qc-luno-$S.log 2>&1
rm -f $RUN/luno-$S/data.npy $RUN/luno-$S/model.npy $RUN/luno-$S/weights.npy
echo ALLDONE
