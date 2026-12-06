#!/usr/bin/env bash
set -euo pipefail
W=/mnt/c/Users/gijsm/Worktrees/rang/robust-solve-s0
RUN=$HOME/Build/tmp/20261205-robust-solve-s0
OBS=/mnt/d/rang/outputs/f2-20261106-01-sim-v/f2sim-v
RANGPY=$HOME/Github/rang/.venv/bin/python
QCPY=$HOME/Build/tmp/20261123-dd15/venv-qc027/bin/python
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 RAYON_NUM_THREADS=4 NUMBA_NUM_THREADS=4
cd $W
mkdir -p $RUN/logs
[ -f $RUN/f2measure-cal.json ] || /usr/bin/time -f "%e s %M KB" -o $RUN/logs/f2measure.time env RUN_DIR=$RUN $RANGPY examples/f2_measure.py RUN/f2measure-cal.json $OBS --class calibrator > $RUN/logs/f2measure.log 2>&1
[ -f $RUN/sim/scan4/rang.npz ] || /usr/bin/time -f "%e s %M KB" -o $RUN/logs/prep-sim.time $RANGPY examples/robust_s0.py prep-sim $RUN $OBS > $RUN/logs/prep-sim.log 2>&1
/usr/bin/time -f "%e s %M KB" -o $RUN/logs/qc-sim.time $QCPY examples/robust_s0.py qc $RUN sim --threads 4 > $RUN/logs/qc-sim.log 2>&1
$RANGPY examples/robust_s0.py score $RUN $RUN/score-sim.json --f2-measure $RUN/f2measure-cal.json > $RUN/logs/score-sim.log 2>&1
echo ALLDONE
