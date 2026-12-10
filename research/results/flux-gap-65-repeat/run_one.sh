#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# flux-gap-65-repeat (research/flux-gap-65-repeat.md section 3): one arm on a
# fresh writable copy of the base with B flagged (#65's prep.py arm), under
# #65's measure.py, nice 19, ionice -c3, not pinned. Run it inside a
# heavy_lock hold, with RUN_ROOT and BUILD exported.
# Usage: run_one.sh ARM TAG   ARM Rp (rang-cut-repeat.yaml) | Ows (oracle_arm.sh ws L1)
set -euo pipefail
H=$(dirname "$(realpath "$0")")
S65=$H/../selfcal-caracal-65
FG=$H/../flux-gap-65
R=${RUN_ROOT:?RUN_ROOT}
B=${BUILD:?BUILD}
export RUN_ROOT=$R BUILD=$B
arm=$1; tag=$2
cfg=$H/rang-cut-repeat.yaml
run=$R/runs/$tag
mkdir -p "$run"
"$B/venv/bin/python" "$S65/prep.py" arm "$R/base.ms" "$run/run.ms" > "$run/prep.out"
chmod -R u+w "$run/run.ms"
case $arm in
  Rp) cmd=("$S65/rang_arm.sh" "$B/venv" "$cfg" "$run/run.ms" "$run/out") ;;
  Ows) cmd=("$FG/oracle_arm.sh" "$run/run.ms" "$run/out" ws L1 4096 2asec 120) ;;
  *) echo "arm $arm"; exit 2 ;;
esac
{
  echo "arm=$arm tag=$tag cmd=${cmd[*]}"
  date --iso-8601=seconds
  echo "harness $(git -C "$H" rev-parse HEAD)"
  cat "$B/venv/BUILD_COMMIT" 2>/dev/null
  uptime
} > "$run/provenance.txt"
rc=0
nice -n 19 ionice -c3 python3 "$S65/measure.py" "$run/measure.json" -- "${cmd[@]}" || rc=$?
echo "rc=$rc" >> "$run/provenance.txt"
exit $rc
