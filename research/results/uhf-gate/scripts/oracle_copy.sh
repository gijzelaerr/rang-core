#!/bin/bash
# SPDX-License-Identifier: MIT
# uhf-gate: a second, receipt-verified copy of one block's fetched MS for the
# oracle branch (amendment 4), so that no oracle step opens the rang arm's MS.
#   oracle_copy.sh D 1752418159   ->  $RUN/D/oracle/1752418159.ms, done/copy-D-oracle
# Launch detached (setsid nohup ... < /dev/null): the first copies died together
# at 13:39:16 on 2026-11-30, most likely on the hangup of their launching
# session. The copy is `rsync -a`, which resumes a partial copy (files that
# cp -a finished carry their mtimes); the receipt check below reads every byte.
B=$1
CB=$2
RUN=$HOME/rang-data/outputs/uhf-gate-20261126
LOCK=$HOME/Github/rang/tools/heavy_lock.py
REC=$HOME/Worktrees/rang/uhf-gate/research/results/uhf-s-fetch/$CB/ms-sha256.txt
O=$RUN/$B/oracle
L=$RUN/logs/copy.log
mkdir -p "$O"
/usr/bin/time -v -o "$RUN/logs/copy-$B-oracle.time" python3 "$LOCK" run --slots 1 --mem 4 -- \
  nice -n 19 ionice -c3 "$HOME/Build/tmp/20261126-uhf-gate/wheel2-venv/bin/python" \
  "$HOME/Worktrees/rang/uhf-gate/research/results/e2-acceptance-scripts/e2_diskguard.py" \
  --path "$HOME" --min-free-gib 2000 --log "$RUN/logs/copy-$B-oracle-guard.jsonl" -- \
  rsync -a "$HOME/rang-data/uhf-s/ms/$CB.ms" "$O/" \
  2>> "$RUN/logs/copy-$B-oracle.err" || { echo "$(date -Is) copy $B oracle failed" >> "$L"; exit 2; }
if (cd "$O" && /usr/bin/time -v -o "$RUN/logs/hash-$B-oracle.time" python3 "$LOCK" run --slots 1 --mem 4 -- \
  nice -n 19 ionice -c3 sha256sum -c --quiet "$REC" > "$RUN/logs/hash-$B-oracle.out" 2>&1); then
  echo "$(date -Is) hash $B oracle equal to receipt" >> "$L"
  touch "$RUN/done/copy-$B-oracle"
else
  echo "$(date -Is) hash $B oracle differs" >> "$L"
  exit 3
fi
