#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# selfcal-fastest (research/selfcal-fastest.md): one selfcal round of #65's
# arm R on its cut (cut-1round.yaml) under profile.py's timers, 16 threads
# pinned to cores 20-35 as #65, in a shared 16-slot hold, nice 19 + ionice -c3.
# #65's base.ms is read only; the run gets a fresh copy with B flagged.
# Usage: profile-cut.sh VENV TAG [config]
set -uo pipefail
H=$(dirname "$(realpath "$0")")
venv=$1; tag=$2; cfg=${3:-$H/cut-1round.yaml}
prep=$H/../selfcal-caracal-65/prep.py
run=$HOME/rang-data/outputs/20261207-selfcal-fastest/$tag
BASE=$HOME/rang-data/outputs/20261205-selfcal-caracal-65/base.ms
[ -f "$run/time.txt" ] && exit 0
mkdir -p "$run"
[ -d "$run/run.ms" ] || "$venv/bin/python" "$prep" arm "$BASE" "$run/run.ms" > "$run/prep.out"
cp "$cfg" "$run/config.yaml"
{ date --iso-8601=seconds; cat "$venv/BUILD_COMMIT"; uptime; } > "$run/provenance.txt"
echo "$(date --iso-8601=seconds) start $tag"
env -u RANG_HEAVY_LOCK_HELD RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy \
  RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 \
  python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 16 --mem 64 -- \
  env RAYON_NUM_THREADS=16 OMP_NUM_THREADS=16 OPENBLAS_NUM_THREADS=16 \
  taskset -c 20-35 nice -n 19 ionice -c3 /usr/bin/time -v -o "$run/time.txt" \
  "$venv/bin/python" "$H/profile.py" "$run/profile.json" -- \
  selfcal --run-dir "$run/run" "$run/config.yaml" "$run/run.ms" > "$run/selfcal.log" 2>&1
echo "$(date --iso-8601=seconds) end $tag rc=$?"
uptime >> "$run/provenance.txt"
