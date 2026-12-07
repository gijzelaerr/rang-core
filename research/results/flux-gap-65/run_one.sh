#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# flux-gap-65: a copy of #65's run_one.sh with the run root and venv as
# parameters (RUN_ROOT, BUILD) and no taskset pin (timing is not measured).
# #65 one timed run (research/selfcal-caracal-65.md 4): a fresh copy of the base
# with B flagged (not timed), then the arm under measure.py, pinned to cores
# 20-35, nice 19, ionice -c3. Run it inside a heavy_lock hold.
# Usage: run_one.sh ARM KIND TAG [LAYOUT]   ARM R|Owg|Ows, KIND smoke|cut
set -euo pipefail
H=$(dirname "$(realpath "$0")")
S65=$H/../selfcal-caracal-65  # #65's unchanged prep.py, score.py, measure.py, rang_arm.sh, rang-cut.yaml
R=${RUN_ROOT:-$HOME/rang-data/outputs/20261207-flux-gap-65}
B=${BUILD:-$HOME/Build/tmp/20261207-flux-gap-65}
arm=$1; kind=$2; tag=$3; layout=${4:-L1}
case $kind in
  smoke) base=$R/smoke-base.ms; size=1024; cell=6asec; solint=16; cfg=$S65/rang-smoke.yaml ;;
  cut) base=$R/base.ms; size=4096; cell=2asec; solint=120; cfg=$S65/rang-cut.yaml ;;
  *) echo "kind $kind"; exit 2 ;;
esac
run=$R/runs/$tag
mkdir -p "$run"
"$B/venv/bin/python" "$S65/prep.py" arm "$base" "$run/run.ms" > "$run/prep.out"
case $arm in
  R) cmd=("$S65/rang_arm.sh" "$B/venv" "$cfg" "$run/run.ms" "$run/out") ;;
  Owg) cmd=("$H/oracle_arm.sh" "$run/run.ms" "$run/out" wg "$layout" "$size" "$cell" "$solint") ;;
  Ows) cmd=("$H/oracle_arm.sh" "$run/run.ms" "$run/out" ws "$layout" "$size" "$cell" "$solint") ;;
  *) echo "arm $arm"; exit 2 ;;
esac
{
  echo "arm=$arm kind=$kind tag=$tag layout=$layout solint=$solint size=$size cell=$cell"
  date --iso-8601=seconds
  echo "harness $(git -C "$H" rev-parse HEAD)"
  cat "$B/venv/BUILD_COMMIT" 2>/dev/null; "$B/venv/bin/python" -c "import rang.core; print(rang.core.extension().__file__)"
  uptime
  env | grep -E '^(RANG_HEAVY|RAYON|OMP|NUMBA)' || true
} > "$run/provenance.txt"
rc=0
# Note 4.2: a run longer than 3x the first R run is stopped and recorded as
# censored (CENSOR_S seconds; timeout's rc 124).
[ -n "${CENSOR_S:-}" ] && cmd=(timeout --signal=TERM --kill-after=60 "$CENSOR_S" "${cmd[@]}")
nice -n 19 ionice -c3 python3 "$S65/measure.py" "$run/measure.json" -- "${cmd[@]}" || rc=$?
echo "rc=$rc" >> "$run/provenance.txt"
exit $rc
