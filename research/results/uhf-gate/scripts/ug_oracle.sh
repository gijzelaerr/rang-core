#!/bin/bash
# SPDX-License-Identifier: MIT
# The UHF gate's oracle branch (research/uhf-gate.md amendment 4): the oracle
# steps of ug_chain.sh (Tricolour 3a, the model column, the CASA arm of
# section 7, CASA's applycal and calibrator rows, J0408-6545's CASA leakage
# image, the target oracle) on a second, receipt-verified copy of the block's
# MS, while the rang arm still runs on its own MS. The branch never opens the
# rang arm's MS or tables: it takes plain file copies of finished stage
# directories and flag versions (ug.py oracle-prep), waiting for each stage.
# The same scripts, the same calls, one booking per step as ug_chain.sh.
#   UG_BLOCK=D|H|A1 OMS=<copy> RO=<branch result dir> LIVE_MS=<rang arm MS>
#   LIVE_RUN=<rang arm run dir> LIVE_R=<rang arm result dir> CONFIG=... INPUT=...
#   C3TEMPLATE=<a c3 summary.json> HOLD_SCORES=1 nohup bash ug_oracle.sh &
# HOLD_SCORES=1 (H): no score is computed (score3b waits for D's rows, section 2).
# Scheduling only (2026-11-30, amendment 4.5): MEM_CAP=<GB> caps every booking
# (A1 small peaks under 1 GB); MODEL_SLOTS (default 32) books casa-model, whose
# predict is bit-identical across thread counts and is checked bit for bit by
# casa-model-check. Every other step keeps ug_chain.sh's slots and threads.
# LIVE_RUN falls back to LIVE_R/rang-run once the serial chain has moved it.
set -u
W=$(cd "$(dirname "$0")/../../../.." && pwd)
U=$W/research/results/uhf-gate/scripts
N=$W/research/results/e2n-scripts
S=$W/research/results/e2-acceptance-scripts
LOCK=$HOME/Github/rang/tools/heavy_lock.py
B=$HOME/Build/tmp/20261126-uhf-gate
WPY=${WPY:-$B/wheel2-venv/bin/python}
PY=${PY:-$W/.venv/bin/python}
FLOOR=${FLOOR:-2000}
HOLD=${HOLD_SCORES:-0}
STRATEGY=$(dirname "$CONFIG")/firstpass_UHF.yaml
export UG_BLOCK UG_ORACLE=1
R=$RO
mkdir -p "$R/done"
LOG=$R/chain-steps.log
note() { echo "$(date -Is) $UG_BLOCK oracle $*" | tee -a "$R/ug-chain.log"; }
did() { [ -e "$R/done/$1" ]; }
source "$HOME/.rang-env.sh" > /dev/null 2>&1
LEAK=1
[ "$UG_BLOCK" = D ] && LEAK=0
case $UG_BLOCK in
  D) export E2N_FCAL=J1939-6342 E2N_XCAL=J1331+3030 E2N_GCAL=J1609+2641 E2N_TARGET=ILTJ153010 E2N_LEAK= ;;
  H) export E2N_FCAL=J1939-6342 E2N_XCAL=J1331+3030 E2N_GCAL=J1605-1734 E2N_TARGET=HD142184 E2N_LEAK=J0408-6545 ;;
  A1) export E2N_FCAL=J1939-6342 E2N_XCAL=3C286-SIM E2N_GCAL=SIM-GCAL E2N_TARGET=SIM-TARGET E2N_LEAK=SIM-GCAL ;;
  *) note "UG_BLOCK $UG_BLOCK"; exit 2 ;;
esac
live_run() {  # the rang arm's run dir, live or as moved by the serial chain
  if [ -e "$LIVE_RUN/state.json" ]; then echo "$LIVE_RUN"; else echo "$LIVE_R/rang-run"; fi
}
stage_done() {  # wait until the rang arm's stage $1 is done (state.json only)
  until python3 -c "import json,sys; s=json.load(open('$(live_run)/state.json'))['stages']; sys.exit(0 if (s.get('$1') or {}).get('status') == 'done' else 1)" 2> /dev/null; do
    sleep 300
  done
}

# step slots GB kind args  (bookings: ug_chain.sh's, from D's measured time-*.txt)
STEPS="
oracle-prep-a 1 8 PREP a flag
tricolour 16 ${TRI_MEM:-128} TRICOLOUR
casa-model ${MODEL_SLOTS:-32} 48 UGW casa-model $CONFIG
oracle-prep-b 1 8 PREP b apply
casa-prep-a 1 8 UG casa-prep-a
casa-run-a 4 64 UG casa-run-a
casa-prep-b 1 8 UG casa-prep-b
casa-run-b 4 64 UG casa-run-b
score3b 1 32 SCORE3B
casa-corr-prep 1 8 UG casa-corr-prep
casa-applycal 4 64 UG casa-applycal
rows-snap-casa 1 16 UG rows-snap casa CORRECTED_DATA FLAG MODEL_DATA $R/rows-casa.npy
oracle-prep-c 1 8 PREP c image
oracle-c3-argv 1 2 UG oracle-c3-argv $C3TEMPLATE
target-unit-on 1 4 ROWSA target-unit-on
leakage-casa 8 48 UG leakage CORRECTED_DATA casa
target-wsclean 16 96 UG target-wsclean 16
target-unit-off 1 4 ROWSA target-unit-off
"
while read -r step slots mem kind rest; do
  [ -n "$step" ] || continue
  did "$step" && continue
  case $step in *leak*) [ $LEAK = 1 ] || continue ;; esac
  case $kind in
    PREP) set -- $rest
          note "waiting for rang's $2 stage"
          stage_done "$2"
          cmd=("$PY" "$U/ug.py" oracle-prep "$OMS" "$R" "$1" "$(live_run)" "$LIVE_MS" "$LIVE_R" "$INPUT") ;;
    TRICOLOUR) cmd=("$PY" "$N/e2n_nash.py" e2_post tricolour "$OMS" "$R" "$INPUT" "$STRATEGY") ;;
    UG) set -- $rest; sub=$1; shift; cmd=("$PY" "$U/ug.py" "$sub" "$OMS" "$R" "$@") ;;
    UGW) set -- $rest; sub=$1; shift; cmd=("$WPY" "$U/ug.py" "$sub" "$OMS" "$R" "$@") ;;  # casa-model: the rang arm's own (threaded) build
    SCORE3B) if [ "$HOLD" = 1 ]; then note "score3b held (section 2: after D's rows)"; continue; fi
             cmd=("$PY" "$N/e2n_nash.py" e2n_score3b "$R" "$OMS") ;;
    ROWSA) set -- $rest; sub=$1; shift; cmd=("$PY" "$N/e2n_nash.py" e2_rows_a "$sub" "$OMS" "$R" "$@") ;;
  esac
  [ -n "${MEM_CAP:-}" ] && [ "$mem" -gt "$MEM_CAP" ] && mem=$MEM_CAP
  t0=$(date +%s)
  echo "$(date -Is) START $step slots=$slots mem=$mem" >> "$LOG"
  RAYON_NUM_THREADS=$slots OMP_NUM_THREADS=$slots python3 "$LOCK" run ${PRIORITY:+--priority $PRIORITY} --slots "$slots" --mem "$mem" -- \
    nice -n 19 ionice -c3 /usr/bin/time -v -o "$R/time-$step.txt" \
    "$WPY" "$S/e2_diskguard.py" --path "$HOME" --min-free-gib "$FLOOR" --log "$R/chain-guard.jsonl" -- \
    "${cmd[@]}" < /dev/null >> "$R/chain.out" 2>&1
  rc=$?
  echo "$(date -Is) END $step rc=$rc $(( $(date +%s) - t0 ))s" >> "$LOG"
  [ "$rc" = 0 ] || { note "stopped at $step rc=$rc"; exit "$rc"; }
  touch "$R/done/$step"
  note "done $step $(( $(date +%s) - t0 ))s"
done <<< "$STEPS"
note "oracle branch finished"
