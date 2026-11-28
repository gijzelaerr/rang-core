#!/bin/bash
# selfcal-io exclusive timing runs on glacier; started early by the coordinator 2026-11-28 at the owner's request (owner away)
O=D:/rang/outputs/20261128-selfcal-io
PY=C:/Users/gijsm/Worktrees/rang/selfcal-io/.venv/Scripts/python.exe
S=C:/Users/gijsm/Worktrees/rang/selfcal-io/research/results/selfcal-io/scripts/pilot.py
L=C:/Users/gijsm/Github/rang/tools/heavy_lock.py
export RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8
echo "== $(date) start"
for arm in TMN TBN TM1 TB1; do
  src=""; case $arm in TM*) src="--src $O/oracle-src";; esac
  python $L run --slots 1 --mem 4 -- $PY $S prepare $arm --out $O
  echo "== $(date) exclusive $arm"
  python $L run -- $PY $S run $arm --out $O $src
done
$PY $S compare TMN TBN --out $O
$PY $S compare TM1 TB1 --out $O
$PY $S clean TMN TBN TM1 TB1 --out $O
echo "== $(date) done"
