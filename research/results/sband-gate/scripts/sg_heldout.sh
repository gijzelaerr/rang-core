#!/bin/bash
# SPDX-License-Identifier: MIT
# The held-out transfer rows of one block (research/sband-gate.md 5.2, amendment
# 1), read once, after every development row of the block is recorded (section 8.4).
# Refuses unless the development chain finished and the coordinator's word is there:
# the file $RR/<block>/HELDOUT-GO, written by hand with the commit that
# records the development rows.
#   SG_BLOCK=S0 HMS=<held-out MS> CHAIN=sg_heldout.sh R=$RR/S0/RH bash sg_start.sh
# Here R is the held-out result directory and DEVR the development one. Same step
# records, guard, locks, OK and ALERT files as sg_chain.sh.
source "$(dirname "$0")/sg_env.sh"
tag=${SG_TAG:-$SG_BLOCK-heldout}
DEVR=${DEVR:-$RR/$SG_BLOCK/R}
export CONFIG=${CONFIG:-$RR/$SG_BLOCK/cfg/$CFGN.yaml}
GO=${GO:-$RR/$SG_BLOCK/HELDOUT-GO}
mkdir -p "$R/done"
LOG=$R/chain-steps.log
step=start
finished=0
note() { echo "$(date -Is) $tag $*" | tee -a "$R/sg-chain.log"; }
on_exit() {
  rc=$?
  if [ "$finished" = 1 ] && [ "$rc" = 0 ]; then
    echo "$(date -Is) $tag finished" > "$R/OK"
  else
    { echo "$(date -Is) $tag ALERT: held-out chain ended at step $step, rc=$rc"
      tail -n 15 "$R/chain.out" 2> /dev/null; } | tee -a "$R/ALERT" >> "$RR/ALERT-$tag"
    note "ALERT: ended at $step rc=$rc"
  fi
}
trap on_exit EXIT
trap 'exit 143' TERM
trap 'exit 130' INT HUP
rm -f "$R/OK"
[ -s "$GO" ] || { note "no $GO: the development rows are not recorded"; exit 2; }
[ -e "$DEVR/done/summary" ] || { note "the development chain has not finished"; exit 2; }
tree_is_wheel || exit 2
H=("$PY" "$SGS/sg_heldout.py")
do_step() {
  step=$1
  local slots=$2 mem=$3
  shift 3
  [ -e "$R/done/$step" ] && return 0
  [ -n "${SLOT_CAP:-}" ] && [ "$slots" -gt "$SLOT_CAP" ] && slots=$SLOT_CAP
  [ -n "${MEM_CAP:-}" ] && [ "$mem" -gt "$MEM_CAP" ] && mem=$MEM_CAP
  local t0 rc
  t0=$(date +%s)
  echo "$(date -Is) START $step slots=$slots mem=$mem" >> "$LOG"
  run_locked "$slots" "$mem" "$R/time-$step.txt" "$R/chain-guard.jsonl" "$@" >> "$R/chain.out" 2>&1
  rc=$?
  echo "$(date -Is) END $step rc=$rc $(($(date +%s) - t0))s" >> "$LOG"
  [ "$rc" = 0 ] || { note "stopped at $step rc=$rc"; exit "$rc"; }
  touch "$R/done/$step"
  note "done $step"
}
do_step h-flag 8 32 "$WPY" -m rang.core_cli flag "$CONFIG" "$HMS"
do_step h-after-flag 1 4 "${H[@]}" after-flag "$HMS" "$DEVR" "$R"
do_step h-model 1 8 "${H[@]}" model "$HMS" "$DEVR" "$R"
for s in ${HSCANS_MS:?"the MS's SCAN_NUMBERs of the held-out primary scans"}; do
  for case in flux flux0 leak18p leak18ap leak18list; do
    do_step "rang-$s-$case" 8 32 "${H[@]}" rang "$HMS" "$DEVR" "$R" "$s" "$case"
    do_step "casa-$s-$case" 8 32 "${H[@]}" casa "$HMS" "$DEVR" "$R" "$s" "$case"
  done
done
do_step h-score 1 4 "${H[@]}" score "$HMS" "$DEVR" "$R"
note "held-out chain finished"
finished=1
