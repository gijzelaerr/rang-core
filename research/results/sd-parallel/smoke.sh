#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# sd-parallel (research/sd-parallel.md): the dev-fixture arms on nash, each in
# its own shared hold, nice 19 + ionice -c3. The branch's dev_bench.py is the
# harness for every arm.
# Usage: smoke.sh   (B, R and the two venvs as below)
set -uo pipefail
H=$(dirname "$(realpath "$0")")
WT=$(realpath "$H/../../..")
R=$HOME/rang-data/outputs/20261207-sd-parallel
B=$HOME/Build/tmp/20261207-sd-parallel
SD='selfcal.terms=[{"type": "Sd", "solint": 120}]'
lock() {
  env -u RANG_HEAVY_LOCK_HELD RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy \
    RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 \
    python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots "$1" --mem 24 -- \
    nice -n 19 ionice -c3 "${@:2}"
}
arm() {  # arm TAG VENV THREADS FIXTURE [--set ...] [--expect ...]
  local tag=$1 venv=$2 j=$3 fx=$4; shift 4
  [ -f "$R/smoke/$tag/bench.json" ] && return 0
  echo "$(date --iso-8601=seconds) start $tag"
  lock "$j" "$venv/bin/python" "$WT/tools/dev_bench.py" "$fx" \
    --rang-core "$venv/bin/rang-core" --threads "$j" --out "$R/smoke/$tag" "$@"
  echo "$(date --iso-8601=seconds) end $tag rc=$?"
}
M=$B/venv-main; N=$B/venv-branch
arm smoke-main-j8 "$M" 8 dev-smoke
arm smoke-branch-j8 "$N" 8 dev-smoke --expect "$R/smoke/smoke-main-j8/bench.json"
arm sd-main-j8 "$M" 8 dev-smoke-sky --set "$SD"
arm sd-branch-j8 "$N" 8 dev-smoke-sky --set "$SD" --expect "$R/smoke/sd-main-j8/bench.json"
arm sd-branch-j2 "$N" 2 dev-smoke-sky --set "$SD" --expect "$R/smoke/sd-main-j8/bench.json"
arm sd-main-j8b "$M" 8 dev-smoke-sky --set "$SD" --expect "$R/smoke/sd-main-j8/bench.json"
arm sd-branch-j8b "$N" 8 dev-smoke-sky --set "$SD" --expect "$R/smoke/sd-main-j8/bench.json"
arm cal-main-j8 "$M" 8 dev-cal
arm cal-branch-j8 "$N" 8 dev-cal --expect "$R/smoke/cal-main-j8/bench.json"
echo "$(date --iso-8601=seconds) smoke done"
