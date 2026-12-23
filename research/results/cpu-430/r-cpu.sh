#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# cpu-430: arm R as amendment 14's r-fair.sh, with N threads (research/cpu-attribution-430.md 4).
# Usage: r-cpu.sh RUN VENV CONFIG N      RUN/run.ms exists. Profile variables (SNEL_PROFILE,
# SNEL_GEMCLEAN_TRACE, SNEL_WGRIDDER_TIMING) and SPY (a py-spy binary) come from the environment.
set -euo pipefail
run=$1; venv=$2; cfg=$3; n=$4; out=$run/out; steps=$out/steps.tsv; ms=$run/run.ms; mkdir -p "$out"
[ -d "$ms" ] && [ ! -L "$ms" ] || { echo "$ms is not a real directory"; exit 2; }
export OMP_NUM_THREADS=$n OPENBLAS_NUM_THREADS=$n MKL_NUM_THREADS=$n RAYON_NUM_THREADS=$n
sed "s/^  threads: 16$/  threads: $n/" "$cfg" > "$run/selfcal.yaml"
grep -q "^  threads: $n$" "$run/selfcal.yaml" || { echo "threads not set"; exit 2; }
pre=(); [ -n "${SPY:-}" ] && pre=("$SPY" record --native --subprocesses --threads --idle --rate 20 \
  --format speedscope -o "$out/selfcal.speedscope.json" --)
rc=0; t0=$(date +%s.%N)
"${pre[@]}" "$venv/bin/snel" selfcal --run-dir "$run/selfcal" "$run/selfcal.yaml" "$ms" > "$out/selfcal.log" 2>&1 || rc=$?
printf '%s\t%s\t%s\t%s\n' selfcal "$t0" "$(date +%s.%N)" "$rc" >> "$steps"
exit $rc
