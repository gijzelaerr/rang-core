#!/bin/bash
# SPDX-License-Identifier: MIT
# S-band gate (research/sband-gate.md section 2): one half of one block as its
# own MS, by uhf-s-fetch's conversion (uhfs_convert.sh: E2-N's mvftoms call -f -a,
# rang's NATIVE_FLAGS, no --applycal, default --quack 1, the local RDB, no token,
# no network) with the frozen katdal scan list, then E2-N's prep step (token
# check, SIGMA_SPECTRUM removed, MS map, FLAG and FLAG_ROW hashes). Reads the
# MVF chunks and venv under ~/rang-data/uhf-s/ only; writes only under the run
# root. A shared heavy-lock job of 2 slots, 12 GB, nice 19 / ionice idle.
#   bash sg_convert.sh CBID HALF SCANS     (HALF: dev | heldout)
# Amendment 2: the run root is RR (the development MSs of 2026-11-27 stay as they
# are), each step runs inside e2_diskguard.py (drive and quota floors, GUARD_PY is
# a python with psutil), and HALF heldout refuses without $RR/<S0|S1>/HELDOUT-GO.
set -u
cb=$1; half=$2; scans=$3
S=$HOME/rang-data/uhf-s
V=$S/venv
RR=${RR:?the run root}
GUARD_PY=${GUARD_PY:-$HOME/rang-data/outputs/20261202-sband-run/wheel/venv/bin/python}
HERE=$(cd "$(dirname "$0")" && pwd)
case $cb in 1747682474) blk=S0 ;; 1680455600) blk=S1 ;; *) exit 2 ;; esac
[ "$half" = heldout ] && [ ! -s "$RR/$blk/HELDOUT-GO" ] && { echo "no $RR/$blk/HELDOUT-GO" >&2; exit 2; }
GUARD=("$GUARD_PY" "$HERE/../../e2-acceptance-scripts/e2_diskguard.py" --path "$RR" --min-free-gib 2000
  --min-quota-gib "${E2_MIN_QUOTA_GIB:-840}" --log "$RR/convert-guard.jsonl" --)
OUT=$RR/$cb/$half
REC=$OUT/receipts
MS=$OUT/$cb-$half.ms
LOCK=$HOME/Github/rang/tools/heavy_lock.py
mkdir -p "$REC"
RDB=$(ls "$S/mvf/$cb/"*.rdb | head -1)
step() { echo "$(date -u +%FT%TZ) $cb $half $1 $2 free $(df -BG --output=avail "$RR" | tail -1 | tr -d ' ')" | tee -a "$OUT/convert.log"; }
if [ ! -e "$REC/mvftoms.done" ]; then
  rm -rf "$MS"
  step mvftoms "start scans $scans"
  echo "$scans" > "$REC/mvftoms-scans.txt"
  python3 "$LOCK" run --no-lend --slots 2 --mem 12 -- nice -n 19 ionice -c3 \
    /usr/bin/time -v -o "$REC/mvftoms.time" "${GUARD[@]}" "$V/bin/python" "$V/bin/mvftoms.py" -f -a \
    --flags static,cam,data_lost,ingest_rfi,predicted_rfi --scans "$scans" -o "$MS" "$RDB" \
    > "$OUT/mvftoms.log" 2>&1
  rc=$?; step mvftoms "rc $rc"; [ $rc -eq 0 ] || exit $rc
  date -u +%FT%TZ > "$REC/mvftoms.done"
fi
if [ ! -e "$REC/prep.done" ]; then
  step prep start
  python3 "$LOCK" run --no-lend --slots 1 --mem 8 -- nice -n 19 ionice -c3 \
    /usr/bin/time -v -o "$REC/prep.time" "${GUARD[@]}" "$V/bin/python" "$S/scripts/uhfs_prep_ms.py" "$MS" "$REC" \
    > "$REC/prep.log" 2>&1
  rc=$?; step prep "rc $rc"; [ $rc -eq 0 ] || exit $rc
  date -u +%FT%TZ > "$REC/prep.done"
fi
du -sb "$MS" > "$REC/ms-bytes.txt"
grep -l -E "token=|eyJ[A-Za-z0-9._-]{20,}" "$OUT"/*.log "$REC"/* 2>/dev/null | sed 's/^/TOKEN FOUND IN: /' || true
step all done
