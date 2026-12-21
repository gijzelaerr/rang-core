#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# caracal-compare-430 arm Q: K's 1GC and K's target flags, then CARACal's selfcal
# sequence by hand with WSClean 3.7 and QuartiCal 0.2.7 delay_and_offset with
# mad_flags (#65's O-ws: w-stacking, layout L1; research/caracal-compare-430.md 2).
# Usage: q.sh ROW RUN_ROOT      (after k.sh's phase C, or R's 1GC; RUN_ROOT/Q is written)
set -euo pipefail
source "$(dirname "$(realpath "$0")")/common.sh"
r=$1; root=$(realpath "$2"); run=$root/Q; out=$run/out; steps=$out/steps.tsv
mkdir -p "$out"
size=$(row "$r" img_npix); cell=$(row "$r" dev.selfcal.img_cell); cell=${cell:-1.3}asec
solint=$(row "$r" solint)
mim=$(row "$r" q_major_iteration_mode)   # amendment 7: "single" from R0s on; empty keeps WSClean's default
ms=$run/run.ms
# Row upstream R (amendment 13.2, R3): R's own 1GC and flags, R/target.ms, in place of K's.
base=$root/K/target-flagged.ms; [ "$(row "$r" upstream)" = R ] && base=$root/R/target.ms
[ -d "$ms" ] || "$PY" "$S65/prep.py" arm "$base" "$ms" > "$out/prep.json"
export NUMBA_CACHE_DIR=$run/numba-cache; mkdir -p "$NUMBA_CACHE_DIR"
image() {  # k column automask; CARACal's argv as #65's oracle_arm.sh, field 0 (split MS)
  ( cd "$out" && apptainer exec "$CASA" wsclean -name "$out/img-$1" \
      -field 0 -data-column "$2" -weight briggs 0 -size "$size" "$size" -padding 1.3 \
      -scale "$cell" -niter 1000000 -gain 0.1 -mgain 0.9 -pol I \
      -channels-out 3 -join-channels -auto-threshold 0.5 -auto-mask "$3" \
      -fit-spectral-pol 2 -save-source-list -no-mfs-weighting \
      -nwlayers-factor 3 -j 16 -abs-mem 100 -parallel-gridding 1 ${mim:+-major-iteration-mode "$mim"} "$ms" )
}
solve() {  # k
  ( cd "$out" && apptainer exec "$FMT" /opt/qc/bin/goquartical \
      input_ms.path="$ms" input_ms.data_column=DATA \
      input_ms.weight_column=WEIGHT_SPECTRUM input_ms.freq_chunk=0 \
      input_model.recipe=MODEL_DATA \
      solver.terms="[G]" solver.iter_recipe="[50]" \
      G.type=delay_and_offset G.time_interval="$solint" G.freq_interval=0 \
      mad_flags.enable=true mad_flags.threshold_bl=10 mad_flags.threshold_global=10 \
      output.products="[corrected_data]" output.columns="[CORRECTED_DATA]" \
      output.flags=true output.overwrite=true \
      output.gain_directory="$out/gains-$1.qc" output.log_directory="$out/qclogs-$1" \
      input_ms.time_chunk="$solint" dask.threads=2 solver.threads=8 )
}
export -f image solve
export out ms size cell solint mim CASA FMT
step image-1 bash -c 'image 1 DATA 10'
step solve-1 bash -c 'solve 1'
step image-2 bash -c 'image 2 CORRECTED_DATA 6'
step solve-2 bash -c 'solve 2'
step image-3 bash -c 'image 3 CORRECTED_DATA 6'
