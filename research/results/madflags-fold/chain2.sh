#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# madflags-fold, second chain: the kernel arm (fold plus the parallel
# mad_flags rule and core exclusions, 37a496f1) against main. Waits (at most
# 3 h) for chain.sh's cut comparison (its branch arm is the fold alone,
# 7a97f142, kept as c-branch), stops chain.sh before its dev benches, then:
# smoke and cut with solver_flags on (s-kernel, c-kernel; FLAG, stores and
# images against main), and tools/dev_bench.py dev-smoke and dev-cal with it
# off, main and kernel. Usage: chain2.sh CHAIN_PID KERNEL_SRC
set -uo pipefail
H=$(dirname "$(realpath "$0")")
S65=$H/../selfcal-caracal-65
MF=$H/../selfcal-madflags
pid=$1; src=$2
R=${RUN_ROOT:-$HOME/rang-data/outputs/20261210-madflags-fold}
B=${BUILD:-$HOME/Build/tmp/20261210-madflags-fold}
lock() {
  local s=$1 m=$2; shift 2
  env -u RANG_HEAVY_LOCK_HELD RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy \
    RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 \
    python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots "$s" --mem "$m" -- "$@"
}
log() { echo "$(date --iso-8601=seconds) $*"; }
deadline=$(( $(date +%s) + 10800 ))
until [ -f "$R/res/identity-cut.out" ] && [ -s "$R/res/identity-cut.out" ]; do
  [ "$(date +%s)" -lt "$deadline" ] || { log "cut comparison not done in 3 h"; exit 1; }
  kill -0 "$pid" 2>/dev/null || { log "chain.sh ended without the cut comparison"; exit 1; }
  sleep 60
done
kill "$pid" 2>/dev/null; sleep 5; pkill -P "$pid" 2>/dev/null
log "chain.sh stopped after the cut comparison"
rm -rf "$R/dev"/*-branch* "$R/dev"/*-main*  # restarted below, both arms
until [ -x "$B/kernel-venv/bin/rang-core" ]; do
  [ "$(date +%s)" -lt "$deadline" ] || { log "kernel venv not built"; exit 1; }
  sleep 60
done
one() {  # kind tag
  local kind=$1 tag=$2 base cfg mem
  case $kind in
    smoke) base=$R/smoke-base.ms; cfg=$MF/rang-smoke-madflags.yaml; mem=16 ;;
    cut) base=$R/base.ms; cfg=$MF/rang-cut-madflags.yaml; mem=40 ;;
  esac
  local run=$R/runs/$tag v=$B/kernel-venv
  rm -rf "$run"; mkdir -p "$run"
  "$v/bin/python" "$S65/prep.py" arm "$base" "$run/run.ms" > "$run/prep.out" || return 1
  { echo "arm=kernel kind=$kind tag=$tag cfg=$cfg"; date --iso-8601=seconds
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
  one $kind $k-kernel || exit 1
  log "compare $kind kernel"
  lock 2 8 nice -n 19 ionice -c3 "$B/main-venv/bin/python" "$H/compare.py" \
    "$R/runs/$k-main" "$R/runs/$k-kernel" "$R/res/identity-$kind-kernel.json" > "$R/res/identity-$kind-kernel.out" 2>&1
  cat "$R/res/identity-$kind-kernel.out"
done
for fx in dev-smoke dev-cal; do
  for arm in main kernel; do
    v=$B/$arm-venv; out=$R/dev/$fx-$arm
    exp=(); [ $arm = kernel ] && exp=(--expect "$R/dev/$fx-main/bench.json")
    log "start $fx $arm"
    lock 8 48 nice -n 19 ionice -c3 "$v/bin/python" "$src/tools/dev_bench.py" "$fx" \
      --rang-core "$v/bin/rang-core" --threads 8 --out "$out" "${exp[@]}" > "$R/dev/$fx-$arm.log" 2>&1
    log "end $fx $arm rc=$?"
  done
done
log "chain2 done"
