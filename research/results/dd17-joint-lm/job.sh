#!/usr/bin/env bash
# job.sh LABEL SLOTS MEM -- SCRIPT ARGS... : one rebuild step under glacier's heavy lock, timed (after DD14's job.sh)
R=D:/rang/outputs/20261215-dd17-420
# amendment 2 ruling: STAGE_WT (scripts, cwd) and STAGE_PY (venv) name the stage's own commit
W=${STAGE_WT:-C:/Users/gijsm/Worktrees/rang/dd-lm-420}
PY=${STAGE_PY:-$W/.venv/Scripts/python.exe}
label=$1; slots=$2; mem=$3; shift 4
export RAYON_NUM_THREADS=$slots OMP_NUM_THREADS=$slots OPENBLAS_NUM_THREADS=$slots MKL_NUM_THREADS=$slots DD17_REBUILT_INPUTS=1
cd $W
s=$(date +%s); echo "$label start $(date -Iseconds) slots=$slots mem=$mem wt=$W py=$PY $*" >> $R/times.log
MSYS_NO_PATHCONV=1 python C:/Users/gijsm/Github/rang/tools/heavy_lock.py run --slots $slots --mem $mem -- \
  $PY -I "$@" >> $R/logs/$label.log 2>&1
rc=$?
echo "$label end $(date -Iseconds) rc=$rc wall=$(( $(date +%s)-s ))s" >> $R/times.log
exit $rc
