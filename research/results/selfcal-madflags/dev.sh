#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# selfcal-madflags byte-identity with mode off on the dev fixtures
# (docs/agents/dev-fixtures.md; note amendment 2): tools/dev_bench.py for the
# base (origin/selfcal-fastest 84143ab0, this branch's parent) and this branch
# on dev-smoke, dev-smoke-sky and dev-cal, the branch with --expect the base.
# Usage: dev.sh WORKTREE  (after chain.sh has built $B/venv)
set -uo pipefail
wt=$1
B=${BUILD:-$HOME/Build/tmp/20261209-selfcal-madflags}
FG=$(dirname "$(realpath "$0")")/../flux-gap-65
lock() {
  local s=$1 m=$2; shift 2
  env -u RANG_HEAVY_LOCK_HELD RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy \
    RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 \
    python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots "$s" --mem "$m" -- "$@"
}
log() { echo "$(date --iso-8601=seconds) $*"; }
deadline=$(( $(date +%s) + 7200 ))
until [ -x "$B/venv/bin/rang-core" ]; do
  [ "$(date +%s)" -lt "$deadline" ] || { log "branch venv not built in 2 h"; exit 1; }
  sleep 60
done
if [ ! -x "$B/base-venv/bin/rang-core" ]; then
  [ -d "$B/base-src" ] || git -C "$HOME/Github/rang" worktree add --detach "$B/base-src" 84143ab0
  log "build base"
  lock 8 24 nice -n 19 ionice -c3 /usr/bin/time -v -o "$B/base-build.time" \
    "$FG/build.sh" "$B/base-src" "$B/base-venv" > "$B/base-build.log" 2>&1 || { log "base build failed"; exit 1; }
fi
for fx in dev-smoke dev-smoke-sky dev-cal; do
  for arm in base branch; do
    v=$B/venv; [ $arm = base ] && v=$B/base-venv
    out=$B/dev/$fx-$arm
    [ -f "$out/bench.json" ] && continue
    exp=(); [ $arm = branch ] && exp=(--expect "$B/dev/$fx-base/bench.json")
    log "start $fx $arm"
    lock 8 48 nice -n 19 ionice -c3 "$v/bin/python" "$wt/tools/dev_bench.py" "$fx" \
      --rang-core "$v/bin/rang-core" --threads 8 --out "$out" "${exp[@]}" > "$B/dev/$fx-$arm.log" 2>&1
    log "end $fx $arm rc=$?"
  done
done
log "dev done"
