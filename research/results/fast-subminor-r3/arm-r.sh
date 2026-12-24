#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# fast-subminor-r3: arms R and RF, `snel selfcal` of snelkat 0.7.0 (cpu-430's r-cpu.sh at 16
# threads, the configuration written by r3rf.py). Usage: arm-r.sh RUN VENV
set -euo pipefail
run=$1; venv=$2; out=$run/out; steps=$out/steps.tsv; ms=$run/run.ms; mkdir -p "$out"
[ -d "$ms" ] && [ ! -L "$ms" ] || { echo "$ms is not a real directory"; exit 2; }
rc=0; t0=$(date +%s.%N)
"$venv/bin/snel" selfcal --run-dir "$run/selfcal" "$run/selfcal.yaml" "$ms" > "$out/selfcal.log" 2>&1 || rc=$?
printf '%s\t%s\t%s\t%s\n' selfcal "$t0" "$(date +%s.%N)" "$rc" >> "$steps"
exit $rc
