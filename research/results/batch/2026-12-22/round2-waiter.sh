#!/bin/bash
# Waits (at most 10 h, every 5 min) for EXCLUSIVE-DONE in the G7 chain log,
# then starts the V image of on-vdiff-reweight and batch-run-1's round 2.
LOG=/home/gijs/rang-data/outputs/20261222-g7-nash/chain.log
ROOT=/home/gijs/rang-data/outputs/20261222-batch
W=/home/gijs/Worktrees/rang/batch-run-1
deadline=$(( $(date +%s) + 36000 ))
echo "$(date -Iseconds) waiter started, deadline $(date -d @$deadline -Iseconds)"
while ! grep -q -F 'EXCLUSIVE-DONE' "$LOG" 2>/dev/null; do
  if [ "$(date +%s)" -ge "$deadline" ]; then
    echo "$(date -Iseconds) TIMEOUT: no EXCLUSIVE-DONE; nothing started"
    exit 1
  fi
  sleep 300
done
echo "$(date -Iseconds) EXCLUSIVE-DONE seen; starting round 2"
date -Iseconds > "$ROOT/round2-started"
cd "$W" || exit 1
python3 /home/gijs/Github/rang/tools/heavy_lock.py run --slots 8 --mem 24 -- nice -n 19 ionice -c3 \
  research/results/batch/2026-12-22/vimage.sh "$W/.venv" "$ROOT/eso137-l/on-vdiff-reweight" \
  > "$ROOT/vimage-on-vdiff-reweight.log" 2>&1 &
start=$(date +%s)
.venv/bin/python tools/batch_run.py run --set research/batch-set-nash.yaml \
  --list research/results/batch/2026-12-22/list.yaml --root "$ROOT" \
  --jobs 3 --no-share --keep-ms --status outputs/status/batch-20261222.md \
  > "$ROOT/runner-round2.log" 2>&1
echo "$(date -Iseconds) round 2 runner rc=$? wall=$(( $(date +%s) - start ))"
wait
date -Iseconds > "$ROOT/round2-done"
