#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# #65 one timed run (research/selfcal-caracal-65.md 4): a fresh copy of the base
# with B flagged (not timed), then the arm under measure.py, pinned to cores
# 20-35, nice 19, ionice -c3. Run it inside a heavy_lock hold.
# Usage: run_one.sh ARM KIND TAG [LAYOUT]   ARM R|Owg|Ows, KIND smoke|cut
set -euo pipefail
H=$(dirname "$(realpath "$0")")
R=$HOME/rang-data/outputs/20261205-selfcal-caracal-65
B=$HOME/Build/tmp/20261205-selfcal-caracal-65
arm=$1; kind=$2; tag=$3; layout=${4:-L1}
case $kind in
  smoke) base=$R/smoke-base.ms; size=1024; cell=6asec; solint=16; cfg=$H/rang-smoke.yaml ;;
  cut) base=$R/base.ms; size=4096; cell=2asec; solint=120; cfg=$H/rang-cut.yaml ;;
  *) echo "kind $kind"; exit 2 ;;
esac
run=$R/runs/$tag
mkdir -p "$run"
"$B/venv/bin/python" "$H/prep.py" arm "$base" "$run/run.ms" > "$run/prep.out"
case $arm in
  R) cmd=("$H/rang_arm.sh" "$B/venv" "$cfg" "$run/run.ms" "$run/out") ;;
  Owg) cmd=("$H/oracle_arm.sh" "$run/run.ms" "$run/out" wg "$layout" "$size" "$cell" "$solint") ;;
  Ows) cmd=("$H/oracle_arm.sh" "$run/run.ms" "$run/out" ws "$layout" "$size" "$cell" "$solint") ;;
  *) echo "arm $arm"; exit 2 ;;
esac
{
  echo "arm=$arm kind=$kind tag=$tag layout=$layout solint=$solint size=$size cell=$cell"
  date --iso-8601=seconds
  echo "harness $(git -C "$H" rev-parse HEAD)"
  sha256sum "$B"/wheel/dist/*.whl
  uptime
  env | grep -E '^(RANG_HEAVY|RAYON|OMP|NUMBA)' || true
} > "$run/provenance.txt"
rc=0
# Note 4.2: a run longer than 3x the first R run is stopped and recorded as
# censored (CENSOR_S seconds; timeout's rc 124).
[ -n "${CENSOR_S:-}" ] && cmd=(timeout --signal=TERM --kill-after=60 "$CENSOR_S" "${cmd[@]}")
taskset -c 20-35 nice -n 19 ionice -c3 python3 "$H/measure.py" "$run/measure.json" -- "${cmd[@]}" || rc=$?
echo "rc=$rc" >> "$run/provenance.txt"
exit $rc
