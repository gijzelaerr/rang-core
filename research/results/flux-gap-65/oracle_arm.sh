#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# flux-gap-65: a copy of #65's oracle_arm.sh with RUN_ROOT as a parameter.
# #65 arm O: CARACal 8f7bb363's selfcal sequence (cal_niter 2) by hand with
# WSClean 3.7 and QuartiCal 0.2.7 (research/selfcal-caracal-65.md 3.3).
# Usage: oracle_arm.sh MS OUT GRID LAYOUT SIZE CELL SOLINT
# -field 3: the cut keeps D's FIELD table, its rows are field 3 (CARACal's split
# would renumber it 0); WSClean images field 0 unless told.
#   GRID ws (w-stacking, as shipped) or wg (-use-wgridder)
#   LAYOUT L1 (time_chunk SOLINT, 2 dask x 8 solver threads) or
#          L2 (time_chunk 0, 1 dask x 16 solver threads)
#   SIZE pixels (4096 cut, 1024 smoke); CELL e.g. 2asec; SOLINT 120 (16 smoke)
set -euo pipefail
ms=$(realpath "$1"); out=$2; grid=$3; layout=$4; size=$5; cell=$6; solint=$7
mkdir -p "$out"; out=$(realpath "$out")
O=$HOME/rang-data/oracle-images
CASA=$O/rang-o-casa_6.7.6.14.sif
FMT=$O/rang-formats-oracle_20261030.sif
R=${RUN_ROOT:-$HOME/rang-data/outputs/20261207-flux-gap-65}
export OMP_NUM_THREADS=16 OPENBLAS_NUM_THREADS=16 MKL_NUM_THREADS=16 NUMBA_NUM_THREADS=16
export NUMBA_CACHE_DIR=$R/numba-cache
mkdir -p "$NUMBA_CACHE_DIR"
steps=$out/steps.tsv; : > "$steps"
step() {  # name, command...
  local name=$1; shift
  local t0; t0=$(date +%s.%N)
  local rc=0
  "$@" > "$out/$name.log" 2>&1 || rc=$?
  printf '%s\t%s\t%s\t%s\n' "$name" "$t0" "$(date +%s.%N)" "$rc" >> "$steps"
  return $rc
}
gridopt=()
[ "$grid" = wg ] && gridopt=(-use-wgridder)
image() {  # k column automask
  ( cd "$out" && apptainer exec "$CASA" wsclean -name "$out/img-$1" \
      -field 3 -data-column "$2" -weight briggs 0 -size "$size" "$size" -padding 1.3 \
      -scale "$cell" -niter 1000000 -gain 0.1 -mgain 0.9 -pol I \
      -channels-out 3 -join-channels -auto-threshold 0.5 -auto-mask "$3" \
      -fit-spectral-pol 2 -save-source-list -no-mfs-weighting \
      -nwlayers-factor 3 -j 16 -abs-mem 100 -parallel-gridding 1 \
      "${gridopt[@]}" "$ms" )
}
case $layout in
  L1) lay=(input_ms.time_chunk="$solint" dask.threads=2 solver.threads=8) ;;
  L2) lay=(input_ms.time_chunk=0 dask.threads=1 solver.threads=16) ;;
  *) echo "layout $layout"; exit 2 ;;
esac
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
      "${lay[@]}" )
}
step image-1 image 1 DATA 10
step solve-1 solve 1
step image-2 image 2 CORRECTED_DATA 6
step solve-2 solve 2
step image-3 image 3 CORRECTED_DATA 6
