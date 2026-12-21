#!/bin/bash
# SPDX-License-Identifier: MIT
# caracal-compare-430 amendment 15 on nash: three timed runs of K (one exclusive
# heavy_lock hold each), then kt/post.sh on round 3 under a shared hold.
# Ends chain.log with CHAIN-DONE or CHAIN-FAILED.
#   setsid nohup bash chain.sh >> chain.log 2>&1 < /dev/null &
set -u
T=/home/gijs/rang-data/outputs/20261221-tier1-K-fair
H=/home/gijs/Worktrees/rang/caracal-430-k-threaded/research/results/caracal-compare-430
F=$H/R0s/kt-fair
S=/home/gijs/rang-data/outputs/20261214-caracal-compare-S0
LOCK="python3 /home/gijs/Github/rang/tools/heavy_lock.py run"
log() { echo "$(date --iso-8601=seconds) $*"; }
trap 'rc=$?; [ $rc = 0 ] && log CHAIN-DONE || log "CHAIN-FAILED rc=$rc"' EXIT
export PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
receipts() {
  local d=$T/receipts/$1 k=$T/$1/K; mkdir -p "$d"
  for f in measure.json result.json provenance.json evidence.json input-check.json node-memory.tsv run.yml.diff \
    out/steps.tsv out/config.sha256 out/phase-D.time; do [ -f "$k/$f" ] && cp "$k/$f" "$d/"; done
  for f in "$k"/output/continuum/selfcal_products/*_cubical.log; do
    [ -f "$f" ] && gzip -c "$f" > "$d/$(basename "$f").gz"; done
  [ -f "$k/out/phase-D.log" ] && gzip -c "$k/out/phase-D.log" > "$d/phase-D.log.gz"
}
# An invalid run (rc 5, neighbour load) keeps its receipts and is repeated as rNb, then rNc.
# The amendment 12 fallback is started by hand: KROW=R0s-kt120 SUF=-120 bash chain.sh
export KROW=${KROW:-R0s-kt}; SUF=${SUF:-}
for n in 1 2 3; do
  [ -f "$T/r$n$SUF.ok" ] && continue
  for try in "" b c; do
    id=r$n$SUF$try
    [ -f "$T/$id.invalid" ] && continue
    log "queue $id ($KROW)"
    $LOCK -- nice -n 19 ionice -c3 "$S/venv/bin/python" "$F/kfair.py" run "$id"; rc=$?
    log "end $id rc=$rc"
    receipts "$id"
    [ $rc = 5 ] || break
    touch "$T/$id.invalid"; bash "$F/clean-run.sh" "$id"
  done
  [ $rc = 0 ] || exit $rc
  if [ $n = 3 ]; then bash "$F/clean-run.sh" "$id-msdir"; echo "$id" > "$T/post-root$SUF"
  else bash "$F/clean-run.sh" "$id"; fi
  touch "$T/r$n$SUF.ok"
done
log ROUNDS-DONE
[ -f "$T/post$SUF.ok" ] && exit 0
used=$(quota -w 2>/dev/null | awk '$1 ~ /^\// {print int($2/1048576); exit}')
if [ -z "$used" ] || [ $((used + 50)) -gt 9800 ]; then log "STOP post: quota ${used:-?} G + 50 G"; exit 3; fi
export PY=$S/venv/bin/python BPY=$S/bdsf-venv/bin/python
export CARACAL_IMAGES=/home/gijs/rang-data/outputs/20261219-tier1-K-threaded/caracal-1717/images
log "queue post (quota $used G)"
$LOCK --slots 16 --mem 64 -- nice -n 19 ionice -c3 /usr/bin/time -v -o "$T/post$SUF.time" \
  bash "$H/R0s/kt/post.sh" "$T/$(cat "$T/post-root$SUF")" "$T/post$SUF" > "$T/post$SUF.log" 2>&1; rc=$?
log "end post rc=$rc"
[ $rc = 0 ] || exit $rc
touch "$T/post$SUF.ok"
