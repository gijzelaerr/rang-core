#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# #65 arm R: rang-core selfcal on a run copy (research/selfcal-caracal-65.md 3.2).
# Usage: rang_arm.sh VENV CONFIG MS OUT
set -euo pipefail
venv=$1; cfg=$(realpath "$2"); ms=$(realpath "$3"); out=$4
mkdir -p "$out"; out=$(realpath "$out")
export RAYON_NUM_THREADS=16 OMP_NUM_THREADS=16 OPENBLAS_NUM_THREADS=16 MKL_NUM_THREADS=16 NUMBA_NUM_THREADS=16
cp "$cfg" "$out/config.yaml"
"$venv/bin/rang-core" selfcal --run-dir "$out/run" "$out/config.yaml" "$ms" > "$out/selfcal.log" 2>&1
