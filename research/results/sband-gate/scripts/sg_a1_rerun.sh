#!/bin/bash
# SPDX-License-Identifier: MIT
# Section 7's run of the held-out scripts on A1 small after amendment 4, for one
# block's shape, through sg_start.sh (watcher, OK and ALERT files as ever). It reuses the
# development tables of the dry run of 2026-12-02 (dry/<block>/R) and makes fresh
# relabelled A1 copies. Scores are not read.
#   SG_BLOCK=S0 bash sg_a1_rerun.sh      one block at a time; 8 slots, 8 GB
source "$(dirname "$0")/sg_env.sh"
OUT=$RR/a1-rerun/$SG_BLOCK
[ -e "$OUT" ] && { echo "$OUT exists" >&2; exit 2; }
[ -e "$RR/dry/$SG_BLOCK/R/done/summary" ] || { echo "no dry-run tables for $SG_BLOCK" >&2; exit 2; }
tree_is_wheel || exit 2
mkdir -p "$RR/a1-rerun"
python3 "$LOCK" run --no-lend --slots 1 --mem 4 -- nice -n 19 ionice -c3 "$PY" "$SGS/sg_dryrun.py" \
  "$HOME/rang-data/fixtures/a1/a1-small.ms" "$OUT" > "$RR/a1-rerun/prep-$SG_BLOCK.out" 2>&1 ||
  { tail -n 20 "$RR/a1-rerun/prep-$SG_BLOCK.out" >&2; exit 1; }
echo "A1 rerun on relabelled development data, not a coordinator's word" > "$OUT/GO"
export SG_TAG=a1-rerun-$SG_BLOCK CHAIN=sg_heldout.sh R=$OUT/RH DEVR=$RR/dry/$SG_BLOCK/R GO=$OUT/GO
export HMS=$OUT/src/$CB-heldout.ms HSCANS_MS=23 CONFIG=$OUT/cfg/$CFGN.yaml SLOT_CAP=8 MEM_CAP=8
bash "$SGS/sg_start.sh"
