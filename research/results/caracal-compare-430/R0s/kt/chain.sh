#!/bin/bash
# caracal-compare-430 amendment 12: arm K on R0s with CARACal + PR #1717, threaded
# (row R0s-kt: cal_cubical.dist_nthread 15, chunking as shipped), the TBB cubical image of
# build.sh. Three tier-1 rounds as R0s/tier1.sh (fresh root each, one exclusive heavy_lock
# hold per run requested only while the lock shows no hold, pinned 20-35, nice 19,
# ionice -c3, quota checked under 9,800 G), then post.sh under a shared hold.
# After each round: receipts to receipts/rN-K/, and a gate (abort on failure) that the
# gocubical argv carries --dist-nthread 15 and both CubiCal logs show 15 threads and no
# "Cannot use TBB". Rounds 1-2 roots are removed; round 3 keeps K/output and
# K/target-flagged.ms for the post (its msdir is removed).
#   setsid nohup bash chain.sh ROW >> chain.log 2>&1 &      ROW R0s-kt (R0s-kt120 fallback)
set -u
# Superseded by R0s/kt-fair/chain.sh (amendment 15). r1-K here is another campaign's input and
# cleanup() below would remove it, so this chain no longer runs.
echo 'superseded by R0s/kt-fair/chain.sh (amendment 15)'; exit 1
ROW=${1:-R0s-kt}
T=/home/gijs/rang-data/outputs/20261219-tier1-K-threaded
S=/home/gijs/rang-data/outputs/20261214-caracal-compare-S0
H=/home/gijs/Worktrees/rang/caracal-430-k-threaded/research/results/caracal-compare-430
LOCK="python3 /home/gijs/Github/rang/tools/heavy_lock.py"
export PY=$S/venv/bin/python BPY=$S/bdsf-venv/bin/python PIN=20-35
export CARACAL=$T/caracal-1717 CARACAL_IMAGES=$T/caracal-1717/images
log() { echo "$(date --iso-8601=seconds) $*"; }
grep -q BUILD-OK "$T/build.log" || { log "no build"; exit 1; }
cleanup() {  # exact literal paths only
  case $1 in
    r1-K) rm -rf -- "/home/gijs/rang-data/outputs/20261219-tier1-K-threaded/r1-K" ;;
    r2-K) rm -rf -- "/home/gijs/rang-data/outputs/20261219-tier1-K-threaded/r2-K" ;;
    r3-K) rm -rf -- "/home/gijs/rang-data/outputs/20261219-tier1-K-threaded/r3-K/K/msdir" ;;
  esac
}
mkdir -p "$T/receipts"
for n in 1 2 3; do
  id=r$n-K; root=$T/$id; rc_dir=$T/receipts/$id
  [ -f "$T/$id.ok" ] && continue
  used=$(quota -w 2>/dev/null | awk '$1 ~ /^\// {print int($2/1048576); exit}')
  if [ -z "$used" ] || [ $((used + 100)) -gt 9800 ]; then
    log "STOP $id: quota ${used:-?} G + 100 G over 9,800 G"; exit 3
  fi
  while ! $LOCK status | grep -q '^exclusive: free' || ! $LOCK status | grep -q '^shared: 0/'; do
    sleep 300
  done
  mkdir -p "$root"
  log "start $id row $ROW (quota $used G, free $(free -g | awk '/Mem:/{print $7}') G)"
  $LOCK run -- "$H/timed.sh" "$ROW" K "$root"; rc=$?
  log "end $id rc=$rc"
  mkdir -p "$rc_dir"
  k=$root/K
  cp "$k/measure.json" "$k/provenance.txt" "$k/out/steps.tsv" "$k/out/config.sha256" "$k/run.yml.diff" "$rc_dir/" 2>/dev/null
  for f in "$k"/output/continuum/selfcal_products/*_cubical.log; do [ -f "$f" ] && gzip -c "$f" > "$rc_dir/$(basename "$f").gz"; done
  grep -E "job (started|complete)|multi-process mode|Cannot use TBB|finished processing tile|Running gocubical|Version .* installed|selfcal: finished" \
    "$k/out/phase-D.log" | cut -c1-2000 > "$rc_dir/phase-D-extract.txt" 2>/dev/null
  grep -iE "flagged|job complete" "$k/out/phase-C.log" | tail -40 | cut -c1-300 > "$rc_dir/phase-C-extract.txt" 2>/dev/null
  [ $rc = 0 ] || { log "FAIL $id, root kept"; exit $rc; }
  # gate: threads reached CubiCal in both calibrate cabs
  nargv=$(grep -c 'Running gocubical.*--dist-nthread 15' "$k/out/phase-D.log")
  nthr=$(cat "$k"/output/continuum/selfcal_products/*_cubical.log | grep -c 'multi-process mode: .* --dist-nthread 15')
  ntbb=$(cat "$k"/output/continuum/selfcal_products/*_cubical.log | grep -c 'Cannot use TBB')
  log "gate $id: argv $nargv/2, threads $nthr/2, no-TBB lines $ntbb"
  [ "$nargv" = 2 ] && [ "$nthr" = 2 ] && [ "$ntbb" = 0 ] || { log "GATE FAIL $id, root kept"; exit 4; }
  cleanup "$id"
  touch "$T/$id.ok"
done
log ROUNDS-DONE
if [ ! -f "$T/post.ok" ]; then
  used=$(quota -w 2>/dev/null | awk '$1 ~ /^\// {print int($2/1048576); exit}')
  if [ -z "$used" ] || [ $((used + 50)) -gt 9800 ]; then log "STOP post: quota ${used:-?} G + 50 G"; exit 3; fi
  log "start post (quota $used G)"
  $LOCK run --slots 16 --mem 40 -- nice -n 19 ionice -c3 /usr/bin/time -v -o "$T/post.time" \
    bash "$H/R0s/kt/post.sh" "$T/r3-K" "$T/post" > "$T/post.log" 2>&1; rc=$?
  log "end post rc=$rc"; [ $rc = 0 ] && touch "$T/post.ok"
fi
log CHAIN-DONE
