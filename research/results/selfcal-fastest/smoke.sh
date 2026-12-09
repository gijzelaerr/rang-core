#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# selfcal-fastest (research/selfcal-fastest.md): the dev-fixture arms on nash,
# main against branch, each in its own shared hold, nice 19 + ionice -c3. The
# branch's dev_bench.py is the harness for every arm.
# Usage: smoke.sh   (venvs in B)
set -uo pipefail
H=$(dirname "$(realpath "$0")")
WT=$(realpath "$H/../../..")
R=$HOME/rang-data/outputs/20261207-selfcal-fastest/smoke
B=$HOME/Build/tmp/20261207-selfcal-fastest
SD='selfcal.terms=[{"type": "Sd", "solint": 120}]'
SD16='selfcal.terms=[{"type": "Sd", "solint": 16}]'
NOAVG='selfcal.average_time=false'  # Sd solves every sample (config check)
CHUNKS='data.chunk_rows=40000'      # one 16-integration interval a chunk
lock() {
  env -u RANG_HEAVY_LOCK_HELD RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy \
    RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 \
    python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots "$1" --mem 24 -- \
    nice -n 19 ionice -c3 "${@:2}"
}
arm() {  # arm TAG VENV THREADS FIXTURE [--set ...] [--expect ...]
  local tag=$1 venv=$2 j=$3 fx=$4; shift 4
  [ -f "$R/$tag/bench.json" ] && return 0
  echo "$(date --iso-8601=seconds) start $tag"
  lock "$j" "$venv/bin/python" "$WT/tools/dev_bench.py" "$fx" \
    --rang-core "$venv/bin/rang-core" --threads "$j" --out "$R/$tag" "$@"
  echo "$(date --iso-8601=seconds) end $tag rc=$?"
}
M=$B/venv-main; N=$B/venv-branch
arm sd16c-main-j8 "$M" 8 dev-smoke-sky --set "$SD16" --set "$NOAVG" --set "$CHUNKS"
arm sd16c-branch-j8 "$N" 8 dev-smoke-sky --set "$SD16" --set "$NOAVG" --set "$CHUNKS" --expect "$R/sd16c-main-j8/bench.json"
arm sd-main-j8 "$M" 8 dev-smoke-sky --set "$SD" --set "$NOAVG"
arm sd-branch-j8 "$N" 8 dev-smoke-sky --set "$SD" --set "$NOAVG" --expect "$R/sd-main-j8/bench.json"
arm sd-branch-j2 "$N" 2 dev-smoke-sky --set "$SD" --set "$NOAVG" --expect "$R/sd-main-j8/bench.json"
arm smoke2r-main-j8 "$M" 8 dev-smoke-2r
arm smoke2r-branch-j8 "$N" 8 dev-smoke-2r --expect "$R/smoke2r-main-j8/bench.json"
arm cal-main-j8 "$M" 8 dev-cal
arm cal-branch-j8 "$N" 8 dev-cal --expect "$R/cal-main-j8/bench.json"
echo "$(date --iso-8601=seconds) smoke done"
