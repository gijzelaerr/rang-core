#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# selfcal-fastest (research/selfcal-fastest.md): profile main's Sd solve on
# dev-smoke-sky + Sd (sd-parallel's arm), one chunk and forced into chunks,
# each in its own shared hold, nice 19 + ionice -c3.
# Usage: profile-smoke.sh VENV TAG [extra dev_bench args]
set -uo pipefail
H=$(dirname "$(realpath "$0")")
venv=$1; tag=$2; shift 2
R=$HOME/rang-data/outputs/20261207-selfcal-fastest/profile
SD='selfcal.terms=[{"type": "Sd", "solint": 120}]'
NOAVG='selfcal.average_time=false'
mkdir -p "$R/$tag/prof"
export PROFILE_PY_VENV=$venv SELFCAL_PROFILE_DIR=$R/$tag/prof
env -u RANG_HEAVY_LOCK_HELD RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy \
  RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 \
  python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 8 --mem 24 -- \
  nice -n 19 ionice -c3 "$venv/bin/python" "$H/../../../tools/dev_bench.py" dev-smoke-sky \
  --rang-core "$H/rang-core-profiled" --threads 8 --out "$R/$tag/bench" \
  --set "$SD" --set "$NOAVG" "$@"
echo "$(date --iso-8601=seconds) $tag rc=$?"
