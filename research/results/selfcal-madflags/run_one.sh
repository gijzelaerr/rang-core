#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# selfcal-madflags: flux-gap-65's run_one.sh with arm Rp (R+, rang-cut-madflags.yaml)
# and this task's run root. A fresh copy of the base with B flagged (#65's
# prep.py arm), then the arm under #65's measure.py, nice 19, ionice -c3, not
# pinned. Run it inside a heavy_lock hold.
# Usage: run_one.sh ARM KIND TAG   ARM R|Rp, KIND smoke|cut
set -euo pipefail
H=$(dirname "$(realpath "$0")")
S65=$H/../selfcal-caracal-65
R=${RUN_ROOT:-$HOME/rang-data/outputs/20261209-selfcal-madflags}
B=${BUILD:-$HOME/Build/tmp/20261209-selfcal-madflags}
arm=$1; kind=$2; tag=$3
case $kind in
  smoke) base=$R/smoke-base.ms; cfg_r=$S65/rang-smoke.yaml; cfg_p=$H/rang-smoke-madflags.yaml ;;
  cut) base=$R/base.ms; cfg_r=$S65/rang-cut.yaml; cfg_p=$H/rang-cut-madflags.yaml ;;
  *) echo "kind $kind"; exit 2 ;;
esac
case $arm in
  R) cfg=$cfg_r ;;
  Rp) cfg=$cfg_p ;;
  *) echo "arm $arm"; exit 2 ;;
esac
run=$R/runs/$tag
mkdir -p "$run"
"$B/venv/bin/python" "$S65/prep.py" arm "$base" "$run/run.ms" > "$run/prep.out"
{
  echo "arm=$arm kind=$kind tag=$tag cfg=$cfg"
  date --iso-8601=seconds
  echo "harness $(git -C "$H" rev-parse HEAD)"
  cat "$B/venv/BUILD_COMMIT" 2>/dev/null
  uptime
} > "$run/provenance.txt"
rc=0
nice -n 19 ionice -c3 python3 "$S65/measure.py" "$run/measure.json" -- \
  "$S65/rang_arm.sh" "$B/venv" "$cfg" "$run/run.ms" "$run/out" || rc=$?
echo "rc=$rc" >> "$run/provenance.txt"
exit $rc
