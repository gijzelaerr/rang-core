#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# caracal-compare-430 amendment 14: arm R, `snel selfcal` as r.sh, no staging (fair.py stages).
# Usage: r-fair.sh RUN VENV CONFIG      RUN/run.ms exists
set -euo pipefail
run=$1; venv=$2; cfg=$3; out=$run/out; steps=$out/steps.tsv; ms=$run/run.ms; mkdir -p "$out"
[ -d "$ms" ] && [ ! -L "$ms" ] || { echo "$ms is not a real directory"; exit 2; }
export OMP_NUM_THREADS=16 OPENBLAS_NUM_THREADS=16 MKL_NUM_THREADS=16 RAYON_NUM_THREADS=16
cp "$cfg" "$run/selfcal.yaml"
rc=0; t0=$(date +%s.%N)
"$venv/bin/snel" selfcal --run-dir "$run/selfcal" "$run/selfcal.yaml" "$ms" > "$out/selfcal.log" 2>&1 || rc=$?
printf '%s\t%s\t%s\t%s\n' selfcal "$t0" "$(date +%s.%N)" "$rc" >> "$steps"
exit $rc
