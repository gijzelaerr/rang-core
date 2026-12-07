#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# flux-gap-65 (research/flux-gap-65.md section 7, stage 3): venv, base copy and
# check, arm R and arm O-ws on #65's cut (round 1), #65's scoring, then flux.py.
# Every heavy step in its own heavy_lock hold, normal priority, nice 19 ionice -c3.
# Nothing is deleted. Usage: chain.sh WORKTREE
set -uo pipefail
H=$(dirname "$(realpath "$0")")
wt=$1
R=${RUN_ROOT:-$HOME/rang-data/outputs/20261207-flux-gap-65}
B=${BUILD:-$HOME/Build/tmp/20261207-flux-gap-65}
SRC=$HOME/rang-data/outputs/20261205-selfcal-caracal-65
export RUN_ROOT=$R BUILD=$B
mkdir -p "$R" "$B"
lock() {  # slots mem cmd...
  local s=$1 m=$2; shift 2
  env -u RANG_HEAVY_LOCK_HELD RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy \
    RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 \
    python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots "$s" --mem "$m" -- "$@"
}
log() { echo "$(date --iso-8601=seconds) $*"; }
if [ ! -x "$B/venv/bin/rang-core" ]; then
  log build
  lock 8 24 nice -n 19 ionice -c3 /usr/bin/time -v -o "$B/build.time" \
    "$H/build.sh" "$wt" "$B/venv" > "$B/build.log" 2>&1 || { log "build failed"; exit 1; }
fi
if [ ! -f "$R/base.verified.json" ]; then
  log "base copy"
  [ -d "$R/base.ms" ] || cp -r "$SRC/base.ms" "$R/base.ms"
  chmod -R u+w "$R/base.ms"
  cp "$SRC/base.ms.manifest.json" "$R/"
  lock 1 4 nice -n 19 ionice -c3 "$B/venv/bin/python" "$H/verify_base.py" \
    "$R/base.ms.manifest.json" "$R/base.ms" "$SRC/base.ms" > "$R/base.verify.out" \
    || { log "base differs from the manifest"; cat "$R/base.verify.out"; exit 1; }
  mv "$R/base.verify.out" "$R/base.verified.json"
fi
for arm in R Ows; do
  tag=c1-$arm
  [ -f "$R/runs/$tag/measure.json" ] && continue
  log "start $tag"
  rc=0; lock 16 96 "$H/run_one.sh" "$arm" cut "$tag" L1 || rc=$?
  log "end $tag rc=$rc"
  [ "$rc" = 0 ] || exit 1
done
if [ ! -f "$R/score/cut1/final.json" ]; then
  log score
  rc=0; lock 16 96 nice -n 19 ionice -c3 /usr/bin/time -v -o "$R/time-score.txt" \
    "$H/score_all.sh" cut1 cut c1-R c1-Ows || rc=$?
  log "scored rc=$rc"
fi
log "chain done"
