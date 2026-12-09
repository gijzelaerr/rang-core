#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# cubical-oracle (research/cubical-oracle.md): arm C on #65's cut, the side
# solves on its snapshots, exports and solution comparisons. Each heavy step in
# its own heavy_lock hold (normal priority), nice 19, ionice -c3. Nothing is
# deleted. Usage: chain.sh   (RUN_ROOT, SOLVE_MEM may be set)
set -uo pipefail
H=$(dirname "$(realpath "$0")")
R=${RUN_ROOT:-$HOME/rang-data/outputs/20261209-cubical}
# Memory (coordinator, 2026-12-09): CARACal's chunk of 240 integrations needs
# about 220 GB (CubiCal's estimate), too much for the shared lock. The solves
# use --data-time-chunk 120 (= the solution interval, so each interval is
# still solved whole; only the per-chunk madmax and noise statistics change)
# and --dist-max-chunks 1: estimate 154 GiB (113 solver + 41 I/O).
SOLVE_MEM=${SOLVE_MEM:-155}
CHUNK=${CHUNK:-120}
export CUBICAL_EXTRA="--dist-max-chunks 1"
CUB=$HOME/rang-data/oracles/caracal-1.2.2/images/stimela_cubical_1.7.8-dev.sif
PY=$HOME/rang-data/oracles/rang-nash/venv-baseline/bin/python
run=$R/runs/C
room() {  # mem: wait (bounded, 10 h) until the shared lock has that much unbooked,
  # so a large request never sits at the head of the queue draining it
  local m=$1 i used
  for i in $(seq 1 120); do
    used=$(python3 "$HOME/Github/rang/tools/heavy_lock.py" status 2>/dev/null |
      sed -n 's#^shared: [0-9]*/[0-9]* slots, \([0-9]*\)/320 GB.*#\1#p')
    [ -n "$used" ] && [ $((320 - used)) -ge "$m" ] &&       ! python3 "$HOME/Github/rang/tools/heavy_lock.py" status 2>/dev/null | grep -q "^queue 1" && return 0
    sleep 300
  done
  log "no room for $m GB in 10 h"; exit 1
}
lock() {  # slots mem cmd...
  local s=$1 m=$2; shift 2
  python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots "$s" --mem "$m" -- nice -n 19 ionice -c3 "$@"
}
log() { echo "$(date --iso-8601=seconds) $*"; }
arm() {  # slots mem steps
  local s=$1 m=$2; shift 2
  log "arm C $*"
  # steps already done (rc 0 in steps.tsv) are skipped without booking the lock
  awk -v s="$*" '$1 == s && $4 == 0 {f = 1} END {exit !f}' "$run/out/steps.tsv" 2>/dev/null && return 0
  [ "$m" -gt 100 ] && room "$m"
  ONLY="$*" lock "$s" "$m" "$H/arm_c.sh" "$R/base.ms" "$run" WEIGHT_SPECTRUM 4096 2asec 120 "$CHUNK"     || { log "arm C $* failed"; exit 1; }
}
export_db() {  # parmdb out.npz
  apptainer exec "$CUB" /opt/venv/bin/python "$H/cubical_export.py" "$1" "$2" > "$2.log" 2>&1
}
arm 16 100 image-1
arm 1 4 snap-1
arm 2 "$SOLVE_MEM" solve-1
arm 16 100 image-2
arm 1 4 snap-2
arm 2 "$SOLVE_MEM" solve-2
arm 16 100 image-3
log "arm C done"
for k in 1 2; do
  log "side $k qc rang"
  lock 16 96 "$H/side_solves.sh" "$run" "$k" 120 "$CHUNK" qc || log "side $k qc failed"
  lock 16 64 "$H/side_solves.sh" "$run" "$k" 120 "$CHUNK" rang || log "side $k rang failed"
done
log "side 1 cbare cw"
room "$SOLVE_MEM"; lock 2 "$SOLVE_MEM" "$H/side_solves.sh" "$run" 1 120 "$CHUNK" cbare || log "side 1 cbare failed"
room "$SOLVE_MEM"; lock 2 "$SOLVE_MEM" "$H/side_solves.sh" "$run" 1 120 "$CHUNK" cw || log "side 1 cw failed"
for k in 1 2; do
  export_db "$run/out/cubical-$k/g-delay-gains-$k-run.parmdb" "$run/side-$k/cubical.npz"
done
for v in cbare cw; do
  export_db "$run/side-1/$v/g-delay-gains-1-snap-1.parmdb" "$run/side-1/$v.npz"
done
for k in 1 2; do
  specs=("C=cubical:$run/side-$k/cubical.npz" "Q=qc:$run/side-$k/gains-qc.qc" "S=rang:$run/side-$k/rang.npz")
  [ "$k" = 1 ] && specs+=("Cbare=cubical:$run/side-1/cbare.npz" "Cw=cubical:$run/side-1/cw.npz")
  "$PY" "$H/compare.py" "$run/compare-$k.json" "$R/base.ms" "${specs[@]}" > "$run/compare-$k.out" 2>&1 \
    || log "compare $k failed"
done
log "chain done"
