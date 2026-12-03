#!/bin/bash
# SPDX-License-Identifier: MIT
# The S-band gate on nash (research/sband-gate.md sections 4-8, amendment 2): the
# rang arm and the post chain of one block's development half. ug_chain.sh (the
# UHF gate) with S band's names, rows and bookings. Out: the J0408-6545 leakage
# steps and the component-model row. In: the copy of the development MS, the
# DATA-state probe (8.2), the primary and polarisation-calibrator model rows (5.2).
# Each step leaves $R/done/<step>, so a second start resumes; `run` and `c3-run`
# are never started twice. Any non-zero step stops the chain. EXIT writes
# $R/OK or $R/ALERT (and $RR/ALERT-<tag>), also on a signal; sg_watch.sh covers
# a kill -9. Start it with sg_start.sh, which starts the watcher too.
#   SG_BLOCK=S0|S1 [MS R CONFIG CONFIG3C INPUT SRC] bash sg_chain.sh [FIRST [LAST]]
# SLOT_CAP and MEM_CAP lower every booking; MEM_FOR="step=GB ..." sets one;
# RUN_SLOTS (16), CORES (a taskset list, section 8.5).
source "$(dirname "$0")/sg_env.sh"
tag=${SG_TAG:-$SG_BLOCK}
R=${R:-$RR/$SG_BLOCK/R}
MS=${MS:-$RR/$SG_BLOCK/$CB-dev.ms}
SRC=${SRC:-$INROOT/$CB/dev/$CB-dev.ms}
CFG=$RR/$SG_BLOCK/cfg
CONFIG=${CONFIG:-$CFG/$CFGN.yaml}
CONFIG3C=${CONFIG3C:-$CFG/$CFGN-3c.yaml}
INPUT=${INPUT:-$SGF/$CB/flaghash-input.json}
STRATEGY=$(dirname "$CONFIG")/mk_rfi_flagging_calibrator_fields_firstpass.yaml
RUN_SLOTS=${RUN_SLOTS:-16}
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
    { echo "$(date -Is) $tag ALERT: chain ended at step $step, rc=$rc"
      tail -n 3 "$LOG" 2> /dev/null
      tail -n 15 "$R/chain.out" 2> /dev/null; } | tee -a "$R/ALERT" >> "$RR/ALERT-$tag"
    note "ALERT: ended at $step rc=$rc"
  fi
}
trap on_exit EXIT
trap 'exit 143' TERM
trap 'exit 130' INT HUP
rm -f "$R/OK"
case $(readlink -m "$MS") in "$INROOT"/*) note "MS is inside $INROOT: refused"; exit 2 ;; esac
tree_is_wheel || exit 2
[ "$(sha256sum < "$STRATEGY" | cut -c1-64)" = "$STRATEGY_SHA" ] || { note "strategy hash differs"; exit 2; }
if ! ls "$SGW"/python/rang/_core*.so > /dev/null 2>&1; then
  ln -s "$("$WPY" -I -c 'import os, rang; print(os.path.dirname(rang.__file__))')/_core.abi3.so" \
    "$SGW/python/rang/_core.abi3.so" || exit 2
fi

# a run halted by the quota guard cannot be restarted (run.started), so refuse to start
# without room for the block's peak: MS + 4 complex columns (MODEL_DATA, CORRECTED_DATA,
# CORRECTED_1GC, CASA's CORRECTED_DATA) + flags, flag versions, images and tables, and for
# what other jobs (UHF H, F8, ...) may still write while it runs: OTHERS_GIB, required, no
# default, because yesterday's figure would be wrong today
if [ ! -e "$R/run.started" ]; then
  case $SG_BLOCK in S0) peak=850 ;; S1) peak=460 ;; esac
  peak=${PEAK_GIB:-$peak}
  if [[ ! ${OTHERS_GIB:-} =~ ^[0-9]+$ ]]; then
    note "OTHERS_GIB is not set: the GiB other jobs may still write while this chain runs"
    exit 6
  fi
  room=$(quota -w -u -f /home 2> /dev/null | awk '$1 ~ /^\// {printf "%d", ($4 - $2) / 1048576}')
  if [ -z "$room" ] || [ $((room - ${E2_MIN_QUOTA_GIB%.*} - OTHERS_GIB)) -lt "$peak" ]; then
    note "quota headroom ${room:-unknown} GiB less the floor $E2_MIN_QUOTA_GIB and others $OTHERS_GIB is under the peak $peak GiB: not started"
    exit 6
  fi
fi

# step slots GB kind args  (bookings: at or above the UHF D chain's measured peaks; D has 1.36x S0's rows)
STEPS="
copy 1 4 SG copy-ms $SRC $INPUT
config-check 1 8 CFGCHECK
data-state 1 8 SG data-state
columns-before 1 2 POST
run $RUN_SLOTS 96 RUN
gate1 1 2 POST
archive 1 4 POST
wcs 1 8 POST
casacore 1 8 POST
casa-ro 1 8 POST
wsclean0 4 24 POST
daskms 8 32 POST
model-row 1 8 SG model-row
c3-flag 1 8 SG c3-flag
c3-run 16 160 C3RUN
c3-unit-on 1 4 SG c3-unit on
ws3c-dirty 8 16 SG ws3c dirty 8
ws3c-clean 16 48 SG ws3c clean 16
c3-unit-off 1 4 SG c3-unit off
score3c 1 24 SG score3c
prep-inplace 1 8 POST
applycal-inplace 2 8 POST
compare-inplace 1 16 POST
snapshot-inplace 1 24 POST
rows-snap-rang 1 8 SG rows-snap rang RANG_CORRECTED_DATA RANG_FLAG RANG_MODEL_DATA $R/rows-rang.npy
drop-corrected-inplace 1 2 POST
qc-avg 4 48 POST
qc-selfcal 4 48 POST
unit-on-a 1 4 POST
unit-off-a 1 4 POST
restore 1 8 RESTORE
tricolour 16 64 TRICOLOUR
casa-model 1 8 SG casa-model $CONFIG
casa-prep-a 1 8 SG casa-prep-a
casa-run-a 2 16 SG casa-run-a
xcal-model 1 8 SG xcal-model
casa-prep-b 1 8 SG casa-prep-b
casa-run-b 2 16 SG casa-run-b
score3b 1 120 SG score3b
casa-corr-prep 1 8 SG casa-corr-prep
casa-applycal 2 8 SG casa-applycal
rows-snap-casa 1 8 SG rows-snap casa CORRECTED_DATA FLAG MODEL_DATA $R/rows-casa.npy
rows-score 1 4 SG rows-score
target-unit-on 1 4 ROWSA target-unit-on
target-wsclean 16 48 SG target-wsclean 16
target-unit-off 1 4 ROWSA target-unit-off
target-score 1 24 SG target-score
selfcal-score 1 16 SG selfcal-score
native-size 1 8 NATIVE
reported 1 2 SG reported
final-restore 1 8 ROWSA final-restore $INPUT
summary 1 4 SUMMARY
"
first=${1:-copy}
last=${2:-summary}
on=0
while read -r step slots mem kind rest; do
  [ -n "$step" ] || continue
  [ "$step" = "$first" ] && on=1
  [ $on = 1 ] || continue
  if [ -e "$R/done/$step" ]; then [ "$step" = "$last" ] && break; continue; fi
  for o in ${MEM_FOR:-}; do [ "${o%%=*}" = "$step" ] && mem=${o#*=}; done
  [ -n "${SLOT_CAP:-}" ] && [ "$slots" -gt "$SLOT_CAP" ] && slots=$SLOT_CAP
  [ -n "${MEM_CAP:-}" ] && [ "$mem" -gt "$MEM_CAP" ] && mem=$MEM_CAP
  case $kind in
    CFGCHECK) cmd=(bash -c "set -e; '$WPY' -m rang.core_cli config check '$CONFIG' '$MS' > '$R/config-check.txt' 2>&1; '$WPY' -m rang.core_cli config check '$CONFIG3C' '$MS' >> '$R/config-check.txt' 2>&1") ;;
    RUN) if [ -e "$R/run.started" ]; then note "run was started before and is not done: not restarted (a decision)"; exit 4; fi
         cmd=("$WPY" "$E2S/e2_timed.py" "$R/run-timed.json" -- "$WPY" -m rang.core_cli run "$CONFIG" "$MS") ;;
    C3RUN) if [ -e "$R/c3-run.started" ]; then note "c3-run was started before and is not done"; exit 4; fi
           cmd=("$WPY" "$E2S/e2_timed.py" "$R/c3-run-timed.json" -- "$WPY" -m rang.core_cli run "$CONFIG3C" "$MS" --run-dir "$R/c3/rang-run") ;;
    POST) cmd=("$PY" "$E2N/e2n_nash.py" e2_post "$step" "$MS" "$R") ;;
    RESTORE) cmd=("$PY" "$E2N/e2n_nash.py" e2_post restore "$MS" "$R" "$INPUT") ;;
    TRICOLOUR) cmd=("$PY" "$E2N/e2n_nash.py" e2_post tricolour "$MS" "$R" "$INPUT" "$STRATEGY") ;;
    SG) set -- $rest; sub=$1; shift
        # WSClean's -j follows a capped booking
        case $sub in ws3c) set -- "$1" "$slots" ;; target-wsclean) set -- "$slots" ;; esac
        cmd=("$PY" "$SGS/sg.py" "$sub" "$MS" "$R" "$@") ;;
    ROWSA) set -- $rest; sub=$1; shift; cmd=("$PY" "$E2N/e2n_nash.py" e2_rows_a "$sub" "$MS" "$R" "$@") ;;
    NATIVE) cmd=("$PY" "$E2N/e2n_native_size.py" "$R/rang-run-moved/calibrate" "$R/casa/tables" "$R/native-size.json") ;;
    SUMMARY) cmd=("$PY" "$SGS/sg_summary.py" "$R" "$SG_BLOCK") ;;
    *) note "unknown kind $kind"; exit 2 ;;
  esac
  case $kind in RUN | C3RUN) touch "$R/$step.started" ;; esac
  t0=$(date +%s)
  bad=$(grep -c "END .* rc=[1-9-]" "$R/post.log" 2> /dev/null)
  echo "$(date -Is) START $step slots=$slots mem=$mem" >> "$LOG"
  run_locked "$slots" "$mem" "$R/time-$step.txt" "$R/chain-guard.jsonl" "${cmd[@]}" >> "$R/chain.out" 2>&1
  rc=$?
  echo "$(date -Is) END $step rc=$rc $(($(date +%s) - t0))s" >> "$LOG"
  [ "$rc" = 0 ] || { note "stopped at $step rc=$rc"; exit "$rc"; }
  # gates 2a-2c return 0 when an oracle container fails (the row then reads "not
  # met" or "not checked"): a WARN file says so instead of leaving it unseen
  now=$(grep -c "END .* rc=[1-9-]" "$R/post.log" 2> /dev/null)
  if [ "${now:-0}" != "${bad:-0}" ]; then
    note "WARN: a container in $step ended non-zero"
    grep "END .* rc=[1-9-]" "$R/post.log" | tail -n 1 >> "$R/WARN"
  fi
  touch "$R/done/$step"
  note "done $step $(($(date +%s) - t0))s"
  [ "$step" = "$last" ] && break
done <<< "$STEPS"
[ -e "$R/done/$last" ] || { note "$last never ran"; exit 5; }
note "chain $first..$last finished"
finished=1
