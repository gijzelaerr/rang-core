#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# selfcal-madflags (research/selfcal-madflags.md section 3): venv, inputs, a
# smoke of R+, the cut arms R+ and R (mode off), byte-identity of R against
# flux-gap-65's c1-R, then F1, F2 and F3. Every heavy step in its own heavy_lock
# hold, normal priority, nice 19 ionice -c3. Usage: chain.sh WORKTREE
set -uo pipefail
H=$(dirname "$(realpath "$0")")
FG=$H/../flux-gap-65
S65=$H/../selfcal-caracal-65
wt=$1
R=${RUN_ROOT:-$HOME/rang-data/outputs/20261209-selfcal-madflags}
B=${BUILD:-$HOME/Build/tmp/20261209-selfcal-madflags}
export RUN_ROOT=$R BUILD=$B
mkdir -p "$R" "$B" "$R/res"
lock() {  # slots mem cmd...
  local s=$1 m=$2; shift 2
  env -u RANG_HEAVY_LOCK_HELD RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy \
    RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 \
    python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots "$s" --mem "$m" -- "$@"
}
log() { echo "$(date --iso-8601=seconds) $*"; }
tm() { local o=$1; shift; /usr/bin/time -v -o "$o" "$@"; }
if [ ! -x "$B/venv/bin/rang-core" ]; then
  log build
  lock 8 24 nice -n 19 ionice -c3 /usr/bin/time -v -o "$B/build.time" \
    "$FG/build.sh" "$wt" "$B/venv" > "$B/build.log" 2>&1 || { log "build failed"; exit 1; }
fi
# The inputs' first copy was started by hand (copy.out); wait for it, at most 3 h.
deadline=$(( $(date +%s) + 10800 ))
while [ -f "$R/copy.out" ] && ! grep -q "copies done" "$R/copy.out"; do
  [ "$(date +%s)" -lt "$deadline" ] || { log "copy not done in 3 h"; exit 1; }
  sleep 60
done
log stage
lock 1 4 nice -n 19 ionice -c3 "$H/stage.sh" > "$R/stage.out" 2>&1 || { log "stage failed"; exit 1; }
if [ ! -d "$R/smoke-base.ms" ]; then
  lock 1 8 nice -n 19 ionice -c3 "$B/venv/bin/python" "$S65/prep.py" smoke "$R/base.ms" "$R/smoke-base.ms" > "$R/smoke-base.out"
fi
for spec in "Rp smoke s-Rp" "Rp cut c1-Rp" "R cut c1-R"; do
  set -- $spec
  [ -f "$R/runs/$3/measure.json" ] && grep -q "rc=0" "$R/runs/$3/provenance.txt" && continue
  log "start $3"
  rc=0; lock 16 96 "$H/run_one.sh" "$1" "$2" "$3" || rc=$?
  log "end $3 rc=$rc"
  [ "$rc" = 0 ] || exit 1
  if [ "$3" = s-Rp ]; then rm -rf "$R/runs/s-Rp/run.ms"; fi
done
log "byte-identity c1-R"
lock 2 8 nice -n 19 ionice -c3 "$B/venv/bin/python" "$H/compare_ref.py" \
  "$R/runs/c1-R/out" "$R/ref/c1-R/out" "$R/res/identity-c1-R.json" > "$R/res/identity.out" 2>&1
cat "$R/res/identity.out"
rm -rf "$R/runs/c1-R/run.ms"  # only its stores and images are compared
log F1
lock 2 8 nice -n 19 ionice -c3 tm "$R/res/time-f1.txt" "$B/venv/bin/python" "$H/f1.py" \
  "$R/base.ms" "$R/runs/c1-Rp/run.ms" "$R/runs/c1-Ows/run.ms" "$R/res/f1.json" > "$R/res/f1.out" 2>&1
cat "$R/res/f1.out"
SRC=$S65/runs/score/cut1/final-vs-Ows.json
rp=$(echo "$R"/runs/c1-Rp/out/run/selfcal/*/final)/image
o=$R/runs/c1-Ows/out/img-3
log "F2 (R+ vs Rf) and F3 flux pair (R+ vs O*)"
lock 4 8 nice -n 19 ionice -c3 "$B/venv/bin/python" "$FG/flux.py" pair "$rp" "$R/cross/Rf/image" "$SRC" "$R/res/Rp-Rf.json" > "$R/res/Rp-Rf.out" 2>&1
lock 4 8 nice -n 19 ionice -c3 "$B/venv/bin/python" "$FG/flux.py" pair "$rp" "$o" "$SRC" "$R/res/Rp-O.json" > "$R/res/Rp-O.out" 2>&1
lock 4 8 nice -n 19 ionice -c3 "$B/venv/bin/python" "$FG/flux.py" pair "$rp" "$R/cross/Xg/image" "$SRC" "$R/res/Rp-Xg.json" > "$R/res/Rp-Xg.out" 2>&1
if [ ! -f "$R/score/cut1/final.json" ]; then
  log "F3 score"
  rc=0; lock 16 96 nice -n 19 ionice -c3 /usr/bin/time -v -o "$R/res/time-score.txt" \
    "$FG/score_all.sh" cut1 cut c1-Rp c1-Ows > "$R/res/score.out" 2>&1 || rc=$?
  log "scored rc=$rc"
fi
log "chain done"
