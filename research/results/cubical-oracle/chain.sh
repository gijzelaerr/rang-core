#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# cubical-oracle (research/cubical-oracle.md): arm C on #65's cut, the side
# solves on its snapshots, exports and solution comparisons. Each heavy step in
# its own heavy_lock hold (normal priority), nice 19, ionice -c3. Nothing is
# deleted. Usage: chain.sh   (RUN_ROOT, SOLVE_MEM may be set)
set -uo pipefail
H=$(dirname "$(realpath "$0")")
R=${RUN_ROOT:-$HOME/rang-data/outputs/20261209-cubical}
SOLVE_MEM=${SOLVE_MEM:-260}
CUB=$HOME/rang-data/oracles/caracal-1.2.2/images/stimela_cubical_1.7.8-dev.sif
PY=$HOME/rang-data/oracles/rang-nash/venv-baseline/bin/python
run=$R/runs/C
lock() {  # slots mem cmd...
  local s=$1 m=$2; shift 2
  python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots "$s" --mem "$m" -- nice -n 19 ionice -c3 "$@"
}
log() { echo "$(date --iso-8601=seconds) $*"; }
arm() {  # slots mem steps
  local s=$1 m=$2; shift 2
  log "arm C $*"
  ONLY="$*" lock "$s" "$m" "$H/arm_c.sh" "$R/base.ms" "$run" WEIGHT_SPECTRUM || { log "arm C $* failed"; exit 1; }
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
  lock 16 96 "$H/side_solves.sh" "$run" "$k" 120 240 qc || log "side $k qc failed"
  lock 16 64 "$H/side_solves.sh" "$run" "$k" 120 240 rang || log "side $k rang failed"
done
log "side 1 cbare cw"
lock 2 "$SOLVE_MEM" "$H/side_solves.sh" "$run" 1 120 240 cbare || log "side 1 cbare failed"
lock 2 "$SOLVE_MEM" "$H/side_solves.sh" "$run" 1 120 240 cw || log "side 1 cw failed"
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
