# DD rebuild for DD17 (#420), nash. Sourced by every step.
set -euo pipefail
R=$HOME/rang-data/outputs/20261215-dd-rebuild
W="$R/D:/rang/outputs"          # the builders' hard-coded D:/rang/outputs, relative to cwd $R
SRC=$R/src                      # rang at dd-lm-420 05b72d27
PY="$SRC/.venv/bin/python"
C2=$HOME/rang-data/outputs/20261215-cal2-rebuild
export RANG_HEAVY_LOCK=$HOME/rang-data/locks/heavy RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 RANG_HEAVY_NICE=19
LOCKPY="python3 $HOME/Github/rang/tools/heavy_lock.py"
NICE="nice -n 19 ionice -c3"
# job NAME SLOTS MEM CMD... : locked, niced, timed, logged to $R/times.log
job() {
  local name=$1 s=$2 m=$3; shift 3
  echo "$name start $(date -Iseconds) slots=$s mem=$m $*" >> $R/times.log
  local t0=$(date +%s) rc=0
  ( cd ${JOBDIR:-$R} && RAYON_NUM_THREADS=$s OMP_NUM_THREADS=$s $LOCKPY run --slots $s --mem $m -- $NICE /usr/bin/time -v -o $R/logs/$name.time "$@" ) > $R/logs/$name.log 2>&1 || rc=$?
  echo "$name end $(date -Iseconds) rc=$rc wall=$(( $(date +%s) - t0 ))s" >> $R/times.log
  return $rc
}
T() { echo "$SRC/tools/oracles/$1"; }
