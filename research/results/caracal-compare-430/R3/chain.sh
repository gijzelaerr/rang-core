#!/bin/bash
# caracal-compare-430 row R3 without arm K (amendment 13, 13.2 confirmed by the owner
# 2026-12-19), nash, nice 19 / ionice -c3, heavy_lock holds of 16 slots (tier 2, D5).
# Order (13.2): R's 1GC and flags (r.sh with R_PHASE=1gc), R's working copy removed,
# Q, post q (sources and the Q1 mask from Q alone), score-Q.ms removed, R's selfcal,
# post rq (R against Q under R0s's frozen bounds), score-R.ms removed, R's diagnostic.
#   setsid nohup bash chain.sh >> chain.log 2>&1 &
# A quota guard stops the chain before a step whose estimated growth would take the
# user's use past 9,800 G. Removals are of this chain's own scratch MSs, by literal
# path, each logged with its size in logs/coordinator.log.
set -u
R=/home/gijs/rang-data/outputs/20261219-caracal-compare-R3/runs
S=/home/gijs/rang-data/outputs/20261214-caracal-compare-S0
H=/home/gijs/Worktrees/rang/caracal-430-r3/research/results/caracal-compare-430
export PY=$S/venv/bin/python BPY=$S/bdsf-venv/bin/python
export RANG_VENV=/home/gijs/rang-data/outputs/20261216-caracal-compare-R2/venv-single
L="python3 /home/gijs/Github/rang/tools/heavy_lock.py run --slots 16"
NI="nice -n 19 ionice -c3"
CL=/home/gijs/rang-data/outputs/20261219-caracal-compare-R3/logs/coordinator.log
BSHA=d70f8520710cf473464188afe67ffd652a68f5cc331a77da39dd48adb8987e26
log() { echo "$(date --iso-8601=seconds) $*"; }
used() { quota -w | tail -1 | awk '{print int($2/1048576)}'; }
guard() {  # STEP GROWTH_G
  local u; u=$(used)
  if [ $((u + $2)) -gt 9800 ]; then log "quota guard: $1 needs ~$2 G, used $u G; stop"; exit 3; fi
  log "quota $u G before $1 (est +$2 G)"
}
gone() {  # what was removed, for logs/coordinator.log (the rm itself is a literal line)
  echo "$(date --iso-8601=seconds) removing chain scratch $1 ($(du -sh "$1" | cut -f1)); quota $(used) G" >> "$CL"
}
arm() {  # NAME ARM MEM_GB [ENV...]
  local n=$1 a=$2 m=$3; shift 3
  [ -f "$R/$n.ok" ] && return 0
  log "start $n (16 slots $m GB)"
  env "$@" $L --mem "$m" -- "$H/timed.sh" R3 "$a" "$R"; rc=$?
  log "end $n rc=$rc"; [ $rc = 0 ] && touch "$R/$n.ok"; return $rc
}
once() {  # NAME MEM_GB CMD...
  local n=$1 m=$2; shift 2
  [ -f "$R/$n.ok" ] && return 0
  log "start $n (16 slots $m GB)"
  $L --mem "$m" -- $NI /usr/bin/time -v -o "$R/$n.time" "$@" > "$R/$n.log" 2>&1; rc=$?
  log "end $n rc=$rc"; [ $rc = 0 ] && touch "$R/$n.ok"; return $rc
}
mkdir -p "$R" "$(dirname "$CL")"
[ "$(cat "$RANG_VENV/BUILD_COMMIT" 2>/dev/null)" = 59f73c17451b00c8659f8e1f8c31ea1346ff8d57 ] || { log "no 59f73c17 build in $RANG_VENV"; exit 1; }
log "harness $(git -C "$H" rev-parse HEAD)"
"$RANG_VENV/bin/rang-core" config check "$H/rang-r3.yaml" && "$RANG_VENV/bin/rang-core" config check "$H/rang-selfcal-r3.yaml" || exit 1
# 1. R's 1GC and flags: stage copy (the run root's own copy of R3's MS), flag, calibrate,
#    apply, target split, initweights, held-out channels.
[ -f "$R/R-1gc.ok" ] || guard R-1gc 900
arm R-1gc R 140 R_PHASE=1gc TAG=-1gc || exit 1
if [ -d "$R/R/1752217944.ms" ]; then
  [ -d "$R/R/target.ms" ] && [ -d "$R/R/run.ms" ] || { log "target.ms or run.ms missing; working copy kept"; exit 1; }
  gone "$R/R/1752217944.ms"
  rm -rf "/home/gijs/rang-data/outputs/20261219-caracal-compare-R3/runs/R/1752217944.ms"
  log "R working copy removed; quota $(used) G"
fi
# 2. Q from R/target.ms.
[ -f "$R/Q.ok" ] || guard Q 350
arm Q Q 96 || exit 1
# 3. post q, with R0s's frozen bounds as R3's (amendment 9, 13.3).
mkdir -p "$R/post"
if [ ! -f "$R/post/bounds.json" ]; then
  cp "$H/R0s/post/bounds.json" "$R/post/bounds.json"
fi
echo "$BSHA  $R/post/bounds.json" | sha256sum -c - || { log "bounds.json SHA-256 differs"; exit 1; }
[ -f "$R/post-q.ok" ] || guard post-q 400
once post-q 64 "$H/post.sh" R3 "$R" q || exit 1
if [ -d "$R/post/score-Q.ms" ]; then
  [ -f "$R/post/F-Q.json" ] && [ -f "$R/post/N-Q.json" ] || exit 1
  gone "$R/post/score-Q.ms"
  rm -rf "/home/gijs/rang-data/outputs/20261219-caracal-compare-R3/runs/post/score-Q.ms"
fi
# 4. R's selfcal (r.sh again: its 1GC steps are skipped by steps.tsv).
[ -f "$R/R.ok" ] || guard R 100
arm R R 140 || exit 1
# 5. post rq: R against Q.
[ -f "$R/post-rq.ok" ] || guard post-rq 400
once post-rq 64 "$H/post.sh" R3 "$R" rq || exit 1
if [ -d "$R/post/score-R.ms" ]; then
  [ -f "$R/post/F-R.json" ] && [ -f "$R/post/read-Q.json" ] || exit 1
  gone "$R/post/score-R.ms"
  rm -rf "/home/gijs/rang-data/outputs/20261219-caracal-compare-R3/runs/post/score-R.ms"
fi
log R3-RQ-DONE
# 6. Amendment 7.3's diagnostic, reported only.
once diag-img 100 env PLANT_ROW=R3 "$H/plant-img.sh" wsc37s "$R/diag/R-wsc37s/img" "$R/R/run.ms" CORRECTED_DATA || exit 1
once diag 16 "$H/R3/diag.sh" "$R" && log R3-DONE
