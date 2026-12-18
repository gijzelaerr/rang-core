#!/bin/bash
# caracal-compare-430 row R0s: tier-1 cost (research/caracal-compare-430.md 4;
# selfcal-caracal-65.md 4.2-4.3). Three rounds of R, K, Q; each run in its own fresh
# root under one exclusive heavy_lock hold, pinned (PIN=20-35, 16 threads), nice 19 and
# ionice -c3 (timed.sh). Q and R start from R0's K target-flagged.ms (as R0s's own Q and
# R did), linked into a real K/ directory of their root; K stages its own copy.
# A hold is requested only while the lock shows no other hold (no exclusive, 0 shared
# slots), and only when the arm's disk need fits under the 9,800 G quota ceiling.
# After each run its receipts go to receipts/rN-ARM/ and the run's root is removed
# (exact literal paths).
#   setsid nohup bash tier1.sh >> tier1.log 2>&1 &
set -u
T=/home/gijs/rang-data/outputs/20261217-tier1-430
R0K=/home/gijs/rang-data/outputs/20261214-caracal-compare-R0/runs/K/target-flagged.ms
S=/home/gijs/rang-data/outputs/20261214-caracal-compare-S0
H=/home/gijs/Worktrees/rang/caracal-430-r2/research/results/caracal-compare-430
LOCK="python3 /home/gijs/Github/rang/tools/heavy_lock.py"
export PY=$S/venv/bin/python BPY=$S/bdsf-venv/bin/python PIN=20-35
export RANG_VENV=/home/gijs/rang-data/outputs/20261216-caracal-compare-R2/venv-single
log() { echo "$(date --iso-8601=seconds) $*"; }
[ "$(cat "$RANG_VENV/BUILD_COMMIT")" = 59f73c17451b00c8659f8e1f8c31ea1346ff8d57 ] || { log "no 59f73c17 build"; exit 1; }
declare -A NEED=([K]=100 [Q]=60 [R]=45)   # GB on disk per run, with margin (82, 52, 39 G measured)
cleanup() {  # exact literal paths only
  case $1 in
    r1-R) rm -rf -- "/home/gijs/rang-data/outputs/20261217-tier1-430/r1-R" ;;
    r1-K) rm -rf -- "/home/gijs/rang-data/outputs/20261217-tier1-430/r1-K" ;;
    r1-Q) rm -rf -- "/home/gijs/rang-data/outputs/20261217-tier1-430/r1-Q" ;;
    r2-R) rm -rf -- "/home/gijs/rang-data/outputs/20261217-tier1-430/r2-R" ;;
    r2-K) rm -rf -- "/home/gijs/rang-data/outputs/20261217-tier1-430/r2-K" ;;
    r2-Q) rm -rf -- "/home/gijs/rang-data/outputs/20261217-tier1-430/r2-Q" ;;
    r3-R) rm -rf -- "/home/gijs/rang-data/outputs/20261217-tier1-430/r3-R" ;;
    r3-K) rm -rf -- "/home/gijs/rang-data/outputs/20261217-tier1-430/r3-K" ;;
    r3-Q) rm -rf -- "/home/gijs/rang-data/outputs/20261217-tier1-430/r3-Q" ;;
  esac
}
mkdir -p "$T/receipts"
for n in 1 2 3; do
  for arm in R K Q; do
    id=r$n-$arm; root=$T/$id
    [ -f "$T/$id.ok" ] && continue
    used=$(quota -w 2>/dev/null | awk '$1 ~ /^\// {print int($2/1048576); exit}')
    if [ -z "$used" ] || [ $((used + NEED[$arm])) -gt 9800 ]; then
      log "STOP $id: quota ${used:-?} G + ${NEED[$arm]} G over 9,800 G"; exit 3
    fi
    while ! $LOCK status | grep -q '^exclusive: free' || ! $LOCK status | grep -q '^shared: 0/'; do
      sleep 300
    done
    mkdir -p "$root"
    if [ "$arm" != K ]; then mkdir -p "$root/K"; ln -sfn "$R0K" "$root/K/target-flagged.ms"; fi
    log "start $id (quota $used G)"
    $LOCK run -- "$H/timed.sh" R0s "$arm" "$root"; rc=$?
    log "end $id rc=$rc"
    mkdir -p "$T/receipts/$id"
    cp "$root/$arm/measure.json" "$root/$arm/provenance.txt" "$T/receipts/$id/" 2>/dev/null
    cp "$root/$arm/out/steps.tsv" "$T/receipts/$id/" 2>/dev/null
    [ $rc = 0 ] || { log "FAIL $id, root kept"; exit $rc; }
    cleanup "$id"
    touch "$T/$id.ok"
  done
done
log TIER1-DONE
