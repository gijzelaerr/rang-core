#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# sd-parallel (research/sd-parallel.md): #65's arm R on its cut, one round
# (cut-1round.yaml), main then branch, each in its own shared 16-slot hold
# pinned as #65 did (cores 20-35, nice 19, ionice -c3). #65's base.ms is
# read only; each arm gets a fresh copy with B flagged (#65's prep.py).
# Usage: cut.sh PREP_PY   (#65's research/results/selfcal-caracal-65/prep.py)
set -uo pipefail
H=$(dirname "$(realpath "$0")")
prep=$1
R=$HOME/rang-data/outputs/20261207-sd-parallel
B=$HOME/Build/tmp/20261207-sd-parallel
BASE=$HOME/rang-data/outputs/20261205-selfcal-caracal-65/base.ms
lock() {
  env -u RANG_HEAVY_LOCK_HELD RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy \
    RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 \
    python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 16 --mem 64 -- "$@"
}
for arm in ${ARMS:-main branch}; do
  run=$R/cut/$arm; venv=$B/venv-$arm
  [ -f "$run/time.txt" ] && continue
  mkdir -p "$run"
  "$venv/bin/python" "$prep" arm "$BASE" "$run/run.ms" > "$run/prep.out"
  cp "$H/cut-1round.yaml" "$run/config.yaml"
  { date --iso-8601=seconds; cat "$venv/BUILD_COMMIT"; uptime; } > "$run/provenance.txt"
  echo "$(date --iso-8601=seconds) start $arm"
  lock env RAYON_NUM_THREADS=16 OMP_NUM_THREADS=16 OPENBLAS_NUM_THREADS=16 \
    taskset -c 20-35 nice -n 19 ionice -c3 /usr/bin/time -v -o "$run/time.txt" \
    "$venv/bin/rang-core" selfcal --run-dir "$run/run" "$run/config.yaml" "$run/run.ms" \
    > "$run/selfcal.log" 2>&1
  echo "$(date --iso-8601=seconds) end $arm rc=$?"
  uptime >> "$run/provenance.txt"
done
echo "$(date --iso-8601=seconds) cut done"
