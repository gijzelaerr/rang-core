#!/bin/bash
# SPDX-License-Identifier: MIT
# uhf-gate amendment 4: copy D's then H's MS for the oracle branch (oracle_copy.sh,
# one at a time: the volume is the bottleneck), and start each block's branch
# (ug_oracle.sh) as soon as its copy equals the receipt. H's branch holds its
# scores (HOLD_SCORES=1, section 2's order). Launch detached:
#   setsid nohup bash oracle_go.sh > $RUN/logs/oracle-go.out 2>&1 < /dev/null &
# Bookings: casa-model at MODEL_SLOTS=16 (bit-identical across threads, checked by
# casa-model-check); everything else as ug_oracle.sh.
set -u
U=$(cd "$(dirname "$0")" && pwd)
RUN=$HOME/rang-data/outputs/uhf-gate-20261126
export RANG_HEAVY_LOCK=$HOME/rang-data/locks/heavy RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320
export RANG_HEAVY_LEND_MAX=0.6 MODEL_SLOTS=${MODEL_SLOTS:-16}
go() {  # block MS-id live-run-dir config hold
  local b=$1 cb=$2
  [ -e "$RUN/done/copy-$b-oracle" ] || bash "$U/oracle_copy.sh" "$b" "$cb" || return
  mkdir -p "$RUN/$b/oracle/R"
  UG_BLOCK=$b OMS=$RUN/$b/oracle/$cb.ms RO=$RUN/$b/oracle/R LIVE_MS=$RUN/$b/$cb.ms \
    LIVE_RUN=$3 LIVE_R=$RUN/$b/R CONFIG=$4 INPUT=$U/../../uhf-s-fetch/$cb/flaghash-input.json \
    C3TEMPLATE=$RUN/D/R/c3/rang-run/image/summary.json HOLD_SCORES=$5 \
    setsid nohup bash "$U/ug_oracle.sh" > "$RUN/$b/oracle/R/oracle.out" 2>&1 < /dev/null &
  echo "$(date -Is) $b oracle branch started"
}
# blocks as arguments (default H only: on 2026-11-30 the coordinator declined the
# D copy for lack of quota; D's rows come from the serial chain)
for b in "${@:-H}"; do
  case $b in
    D) go D 1752418159 "$RUN/D/R/rang-run" "$RUN/D/cfg/uhf-dev.yaml" 0 ;;
    H) go H 1726220298 "$RUN/H/1726220298.ms.rang-run" "$RUN/H/cfg/uhf-heldout.yaml" 1 ;;
  esac
done
wait
