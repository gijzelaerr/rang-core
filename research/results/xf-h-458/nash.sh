#!/bin/bash
# SPDX-License-Identifier: MIT
# Issue #458 on nash (README.md here). Run root ~/rang-data/outputs/20261215-xf-458,
# this directory's scripts copied into it. Phases:
#   tables              tables.py: stored H tables only            -> tables.json
#   copy                J1331+3030's rows of H's MS, FLAG of the CASA Xf solve
#                       (flag version rang_apply_20261130T125423Z)  -> h3c286.ms, copy.json
#   caltables           H's stored K G B Gpol Kcross Xf, both tools -> tables/{rang,casa}
#   setjy               the gate's setjy on the copy (MODEL_DATA)
#   arm <name>...       the gate's polcal Xf call with the arm's pre-apply mix -> arms/<name>/Xf
#   score               score458.py                                 -> score.json, signed.json
# Every phase runs under the heavy lock at nice 19, ionice -c3, timed with time -v.
set -euo pipefail
R=$HOME/rang-data/outputs/20261215-xf-458
G=$HOME/rang-data/outputs/uhf-gate-20261126/H
MS=$G/1726220298.ms
V=$HOME/rang-data/outputs/20261214-l1-oracle
CASAPY=$V/venv-casa/bin/python
RANGPY=$V/venv-rang3/bin/python
ORACLE=$V/src3/examples/oracle_pol.py
export RANG_HEAVY_LOCK=$HOME/rang-data/locks/heavy RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 RANG_HEAVY_NICE=19
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
LOCK=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run)
NICE=(nice -n 19 ionice -c3)
cd "$R"
t() {  # t LABEL SLOTS MEM -- cmd...
  local label=$1 slots=$2 mem=$3; shift 4
  local s; s=$(date +%s.%N)
  local rc=0
  /usr/bin/time -v -o "$R/time-$label.txt" "${LOCK[@]}" --slots "$slots" --mem "$mem" -- "${NICE[@]}" "$@" || rc=$?
  echo "$(date -Is) $label rc=$rc $(python3 -c "print(round($(date +%s.%N) - $s, 1))") s" >> "$R/timings.log"
  return $rc
}
case $1 in
tables)
  t tables 1 4 -- "$RANGPY" "$R/tables.py" "$G/R" "$MS" > "$R/tables.json" ;;
copy)
  [ ! -e "$R/h3c286.ms" ] || { echo "h3c286.ms exists"; exit 1; }
  t copy 1 8 -- "$CASAPY" "$R/xf458_casa.py" copy "$MS" 1 rang_apply_20261130T125423Z \
    "$R/h3c286.ms" "$R/copy.json" ;;
caltables)
  for s in rang casa; do
    mkdir -p "$R/tables/$s"
    src=$G/R/rang-run/calibrate; [ $s = casa ] && src=$G/R/casa/tables
    for n in K G B Gpol Kcross Xf; do
      [ ! -e "$R/tables/$s/$n" ] || { echo "tables/$s/$n exists"; exit 1; }
      cp -r "$src/$n" "$R/tables/$s/$n"
    done
  done ;;
setjy)
  "$CASAPY" "$R/xf458_casa.py" spec "$G/R" "$R" setjy "$R/setjy-spec.json"
  t setjy 1 8 -- "$CASAPY" -I "$ORACLE" tasks "$R/setjy-spec.json" "$R/setjy-tasks.json" ;;
arm)
  shift
  for a in "$@"; do
    [ ! -e "$R/arms/$a" ] || { echo "arms/$a exists"; exit 1; }
    mkdir -p "$R/arms/$a"
    "$CASAPY" "$R/xf458_casa.py" spec "$G/R" "$R" "$a" "$R/arms/$a/spec.json"
    (cd "$R/arms/$a" && t "arm-$a" 1 8 -- "$CASAPY" -I "$ORACLE" tasks spec.json tasks.json)
  done ;;
score)
  t score 1 4 -- "$RANGPY" "$R/score458.py" "$G/R" "$MS" "$R" > "$R/score.json" ;;
*) echo "usage: nash.sh tables|copy|caltables|setjy|arm NAME...|score"; exit 2 ;;
esac
echo "PHASE $1 DONE $(date -Is)"
