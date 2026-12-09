#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# madflags-fold (issue #435): selfcal.solver_flags folded into the Sd solve.
# Main (origin/main fb8aa11e) against this branch, on nash, every heavy step
# in its own heavy_lock hold (shared, normal priority), nice 19 ionice -c3:
#   1. venvs of both arms;
#   2. #65's base copied into this run root, the 300 s smoke cut made from it;
#   3. with solver_flags on (selfcal-madflags' rang-*-madflags.yaml): smoke
#      and #65's cut, main then branch; FLAG of the run MS and the gain
#      stores and images compared (compare.py);
#   4. with it off: tools/dev_bench.py dev-smoke and dev-cal, the branch with
#      --expect main.
# Usage: chain.sh MAIN_SRC BRANCH_SRC   (worktrees on nash)
set -uo pipefail
H=$(dirname "$(realpath "$0")")
S65=$H/../selfcal-caracal-65
MF=$H/../selfcal-madflags
FG=$H/../flux-gap-65
main_src=$1; branch_src=$2
R=${RUN_ROOT:-$HOME/rang-data/outputs/20261210-madflags-fold}
B=${BUILD:-$HOME/Build/tmp/20261210-madflags-fold}
SRC65=$HOME/rang-data/outputs/20261205-selfcal-caracal-65
mkdir -p "$R/runs" "$R/res" "$R/dev" "$B"
lock() {  # slots mem cmd...
  local s=$1 m=$2; shift 2
  env -u RANG_HEAVY_LOCK_HELD RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy \
    RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 \
    python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots "$s" --mem "$m" -- "$@"
}
log() { echo "$(date --iso-8601=seconds) $*"; }
for arm in main branch; do
  src=$main_src; [ $arm = branch ] && src=$branch_src
  if [ ! -x "$B/$arm-venv/bin/rang-core" ]; then
    log "build $arm"
    lock 8 24 nice -n 19 ionice -c3 /usr/bin/time -v -o "$R/res/build-$arm.time" \
      "$H/build.sh" "$src" "$B/$arm-venv" > "$R/res/build-$arm.log" 2>&1 || { log "build $arm failed"; exit 1; }
  fi
done
V=$B/main-venv
if [ ! -f "$R/base.copied" ]; then
  log "base copy"
  lock 1 4 nice -n 19 ionice -c3 cp -r "$SRC65/base.ms" "$R/base.ms" || exit 1
  chmod -R u+w "$R/base.ms"
  cp "$SRC65/base.ms.manifest.json" "$R/"
  lock 2 8 nice -n 19 ionice -c3 "$V/bin/python" "$FG/verify_base.py" "$R/base.ms.manifest.json" \
    "$R/base.ms" "$SRC65/base.ms" > "$R/base.verified.json" || { log "base verify failed"; exit 1; }
  touch "$R/base.copied"
fi
if [ ! -d "$R/smoke-base.ms" ]; then
  lock 1 8 nice -n 19 ionice -c3 "$V/bin/python" "$S65/prep.py" smoke "$R/base.ms" "$R/smoke-base.ms" > "$R/smoke-base.out"
fi
one() {  # arm kind tag
  local arm=$1 kind=$2 tag=$3 base cfg mem
  case $kind in
    smoke) base=$R/smoke-base.ms; cfg=$MF/rang-smoke-madflags.yaml; mem=16 ;;
    cut) base=$R/base.ms; cfg=$MF/rang-cut-madflags.yaml; mem=40 ;;
  esac
  local run=$R/runs/$tag v=$B/$arm-venv
  [ -f "$run/measure.json" ] && grep -q "rc=0" "$run/provenance.txt" && return 0
  rm -rf "$run"; mkdir -p "$run"
  "$v/bin/python" "$S65/prep.py" arm "$base" "$run/run.ms" > "$run/prep.out" || return 1
  { echo "arm=$arm kind=$kind tag=$tag cfg=$cfg"; date --iso-8601=seconds
    echo "harness $(git -C "$H" rev-parse HEAD)"; cat "$v/BUILD_COMMIT"; uptime; } > "$run/provenance.txt"
  log "start $tag"
  local rc=0
  lock 16 $mem nice -n 19 ionice -c3 python3 "$S65/measure.py" "$run/measure.json" -- \
    "$S65/rang_arm.sh" "$v" "$cfg" "$run/run.ms" "$run/out" || rc=$?
  echo "rc=$rc" >> "$run/provenance.txt"
  log "end $tag rc=$rc"
  return $rc
}
for kind in smoke cut; do
  k=${kind:0:1}
  one main $kind $k-main || exit 1
  one branch $kind $k-branch || exit 1
  log "compare $kind"
  lock 2 8 nice -n 19 ionice -c3 "$V/bin/python" "$H/compare.py" \
    "$R/runs/$k-main" "$R/runs/$k-branch" "$R/res/identity-$kind.json" > "$R/res/identity-$kind.out" 2>&1
  cat "$R/res/identity-$kind.out"
done
for fx in dev-smoke dev-cal; do
  for arm in main branch; do
    v=$B/$arm-venv; out=$R/dev/$fx-$arm
    [ -f "$out/bench.json" ] && continue
    exp=(); [ $arm = branch ] && exp=(--expect "$R/dev/$fx-main/bench.json")
    log "start $fx $arm"
    lock 8 48 nice -n 19 ionice -c3 "$v/bin/python" "$branch_src/tools/dev_bench.py" "$fx" \
      --rang-core "$v/bin/rang-core" --threads 8 --out "$out" "${exp[@]}" > "$R/dev/$fx-$arm.log" 2>&1
    log "end $fx $arm rc=$?"
  done
done
log "chain done"
