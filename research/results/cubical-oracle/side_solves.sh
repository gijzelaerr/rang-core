#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# cubical-oracle (research/cubical-oracle.md): the other solvers on arm C's
# snapshot of round K (snap-K.ms: DATA, round K's MODEL_DATA, FLAG as CubiCal
# saw them), so every solution of the round has the same inputs.
#   qc     QuartiCal 0.2.7 delay_and_offset with #65 arm O's settings (L1),
#          writing only a QC_CORRECTED_DATA column (FLAG not written)
#   rang   rang's Sd solve (rang_sd.py), nothing written
#   cbare  CubiCal f-slope as shipped but madmax and prior/posterior error
#          flagging off, solve only (--out-mode so, no flags saved)
#   cw     CubiCal as shipped with weight column WEIGHT (CARACal's default),
#          solve only, no flags saved
# Usage: side_solves.sh RUN_DIR K [SOLINT CHUNK] [which ...]
set -euo pipefail
H=$(dirname "$(realpath "$0")")
run=$(realpath "$1"); k=$2; solint=${3:-120}; chunk=${4:-240}; shift 4 || shift $#
which=("$@"); [ ${#which[@]} = 0 ] && which=(qc rang cbare cw)
ms=$run/snap-$k.ms; out=$run/side-$k; mkdir -p "$out"
FMT=$HOME/rang-data/oracle-images/rang-formats-oracle_20261030.sif
PY=${PY:-$HOME/rang-data/oracles/rang-nash/venv-baseline/bin/python}
export OMP_NUM_THREADS=16 OPENBLAS_NUM_THREADS=16 MKL_NUM_THREADS=16 NUMBA_NUM_THREADS=16
export NUMBA_CACHE_DIR=$run/numba-cache
t() { local name=$1; shift; /usr/bin/time -v -o "$out/$name.time" "$@" > "$out/$name.log" 2>&1; }
for w in "${which[@]}"; do
  [ -f "$out/$w.done" ] && continue
  case $w in
    qc) ( cd "$out" && t qc apptainer exec "$FMT" /opt/qc/bin/goquartical \
          input_ms.path="$ms" input_ms.data_column=DATA \
          input_ms.weight_column=WEIGHT_SPECTRUM input_ms.freq_chunk=0 \
          input_model.recipe=MODEL_DATA \
          solver.terms="[G]" solver.iter_recipe="[50]" \
          G.type=delay_and_offset G.time_interval="$solint" G.freq_interval=0 \
          mad_flags.enable=true mad_flags.threshold_bl=10 mad_flags.threshold_global=10 \
          output.products="[corrected_data]" output.columns="[QC_CORRECTED_DATA]" \
          output.flags=false output.overwrite=true \
          output.gain_directory="$out/gains-qc.qc" output.log_directory="$out/qclogs" \
          input_ms.time_chunk="$solint" dask.threads=2 solver.threads=8 ) ;;
    rang) t rang "$PY" "$H/rang_sd.py" "$ms" "$out/rang.npz" "$solint" ;;
    cbare) t cbare "$H/cubical_solve.sh" "$ms" "$out/cbare" "$k" "$solint" "$chunk" WEIGHT_SPECTRUM \
             --out-mode so --madmax-enable 0 --g-max-prior-error 0 --g-max-post-error 0 \
             --flags-save 0 --flags-save-legacy 0 ;;
    cw) t cw "$H/cubical_solve.sh" "$ms" "$out/cw" "$k" "$solint" "$chunk" WEIGHT \
          --out-mode so --flags-save 0 --flags-save-legacy 0 ;;
    *) echo "unknown $w"; exit 2 ;;
  esac
  touch "$out/$w.done"
done
