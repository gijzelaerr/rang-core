#!/bin/bash
# SPDX-License-Identifier: MIT
# Section 7's run of the held-out scripts on A1 small after amendment 4, for one
# block's shape. It reuses the development tables of the dry run of 2026-12-02
# (dry/<block>/R) and makes fresh relabelled A1 copies. Scores are not read.
#   SG_BLOCK=S0 bash sg_a1_rerun.sh        one block at a time
# One booking of 8 slots and 8 GB holds the whole run; the steps nest inside it, so no
# step can wait in the queue ahead of another job. Refuses (rc 7, nothing written)
# unless lock_free says the booking would start at once, and withdraws its ticket
# (rc 7) when the hold is not granted within 60 s. The OK and ALERT files and
# sg_watch.sh are the chain's.
source "$(dirname "$0")/sg_env.sh"
OUT=$RR/a1-rerun/$SG_BLOCK
export SG_TAG=a1-rerun-$SG_BLOCK R=$OUT/RH DEVR=$RR/dry/$SG_BLOCK/R GO=$OUT/GO
export HMS=$OUT/src/$CB-heldout.ms HSCANS_MS=23 CONFIG=$OUT/cfg/$CFGN.yaml SLOT_CAP=8 MEM_CAP=8
if [ "${1:-}" = --held ]; then
  touch "$R/held"
  nice -n 19 ionice -c3 "$PY" "$SGS/sg_dryrun.py" "$HOME/rang-data/fixtures/a1/a1-small.ms" "$OUT"     > "$R/prep.out" 2>&1 || { echo "sg_dryrun.py failed" >&2; exit 1; }
  echo "A1 rerun on relabelled development data, not a coordinator's word" > "$GO"
  exec bash "$SGS/sg_heldout.sh"
fi
[ -e "$OUT" ] && { echo "$OUT exists" >&2; exit 2; }
[ -e "$DEVR/done/summary" ] || { echo "no dry-run tables for $SG_BLOCK" >&2; exit 2; }
tree_is_wheel || exit 2
lock_free 8 8 || { echo "$(date -Is) lock not free for 8 slots, 8 GB: refused"; exit 7; }
mkdir -p "$R"
{
  date -Is
  echo "tree $(git -C "$SGW" rev-parse HEAD), python/core/src $WHEEL_COMMIT"
  sha256sum "$SGS"/*.sh "$SGS"/*.py
  quota -s
} > "$R/launch.txt" 2>&1
setsid nohup python3 "$LOCK" run --no-lend --slots 8 --mem 8 -- bash "$SGS/sg_a1_rerun.sh" --held   > "$R/sg-chain.out" 2>&1 < /dev/null &
pid=$!
echo "$pid" > "$R/chain.pid"
for _ in $(seq 1 30); do
  [ -e "$R/held" ] && break
  kill -0 "$pid" 2> /dev/null || break
  sleep 2
done
if [ ! -e "$R/held" ]; then
  kill "$pid" 2> /dev/null
  for _ in $(seq 1 15); do kill -0 "$pid" 2> /dev/null || break; sleep 2; done
  kill -0 "$pid" 2> /dev/null && { echo "pid $pid did not stop: look at $OUT" >&2; exit 1; }
  rm -rf "$OUT"
  echo "$(date -Is) the hold was not granted in 60 s: ticket withdrawn"
  exit 7
fi
setsid nohup bash "$SGS/sg_watch.sh" "$pid" "$R" "$SG_TAG" > "$R/sg-watch.out" 2>&1 < /dev/null &
echo "$(date -Is) $SG_TAG runs: pid $pid, log $R/sg-chain.log"
