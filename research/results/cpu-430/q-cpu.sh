#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# cpu-430: amendment 14/16 q-fair.sh with WSClean line-buffered (stdbuf -oL) for phase stamps.
# q.sh's sequence and argv; differences are the environment settings below, no staging
# (fair.py stages), and image-3 without the MODEL_DATA write (R's final image makes none).
# Usage: q-fair.sh RUN STEP...     RUN/run.ms exists; STEP image-1 solve-1 image-2 solve-2 image-3
# FAIR_MS: the MS, when it is not RUN/run.ms (the search). Env: SIF GRIDDER PG [PDEC] [PREO] DT ST NC (numba cache directory)
set -euo pipefail
run=$1; shift; out=$run/out; steps=$out/steps.tsv; ms=${FAIR_MS:-$run/run.ms}; mkdir -p "$out"
[ -d "$ms" ] && [ ! -L "$ms" ] || { echo "$ms is not a real directory"; exit 2; }
FMT=/home/gijs/rang-data/oracle-images/rang-formats-oracle_20261030.sif
NT=${NT:-16}   # cpu-430 amendment 1: threads (16 as amendment 14)
export OMP_NUM_THREADS=$NT OPENBLAS_NUM_THREADS=$NT MKL_NUM_THREADS=$NT NUMBA_NUM_THREADS=$NT
gr=(-gridder "$GRIDDER"); [ "$GRIDDER" = wstacking ] && gr+=(-wstack-nwlayers-factor 3)
[ -n "${PDEC:-}" ] && gr+=(-parallel-deconvolution "$PDEC")
[ -n "${PREO:-}" ] && gr+=(-parallel-reordering "$PREO")
last=(); [ -n "${AMN:-}" ] && last=(-auto-mask-nmiter "$AMN")   # amendment 16, Q-conv: image 3 only
[ -n "${TMPD:-}" ] && gr+=(-temp-dir "$TMPD")            # amendment 16, image 3 alone
image() {  # k column automask [extra...]
  local k=$1 col=$2 am=$3; shift 3
  ( cd "$out" && apptainer exec "$SIF" stdbuf -oL -eL wsclean -name "$out/img-$k" \
      -field 0 -data-column "$col" -weight briggs 0 -size 4096 4096 -padding 1.3 \
      -scale 2.0asec -niter 1000000 -gain 0.1 -mgain 0.9 -pol I \
      -channels-out 3 -join-channels -auto-threshold 0.5 -auto-mask "$am" \
      -fit-spectral-pol 2 -save-source-list -no-mf-weighting \
      -j "$NT" -abs-mem 100 -parallel-gridding "$PG" "${gr[@]}" \
      -major-iteration-mode single "$@" "$ms" )
}
solve() {  # k
  ( cd "$out" && apptainer exec --env NUMBA_CACHE_DIR="$NC" "$FMT" /opt/qc/bin/goquartical \
      input_ms.path="$ms" input_ms.data_column=DATA \
      input_ms.weight_column=WEIGHT_SPECTRUM input_ms.freq_chunk=0 \
      input_model.recipe=MODEL_DATA \
      solver.terms="[G]" solver.iter_recipe="[50]" \
      G.type=delay_and_offset G.time_interval=120 G.freq_interval=0 \
      mad_flags.enable=true mad_flags.threshold_bl=10 mad_flags.threshold_global=10 \
      output.products="[corrected_data]" output.columns="[CORRECTED_DATA]" \
      output.flags=true output.overwrite=true \
      output.gain_directory="$out/gains-$1.qc" output.log_directory="$out/qclogs-$1" \
      input_ms.time_chunk=120 dask.threads="$DT" solver.threads="$ST" )
}
step() {  # name cmd...
  local name=$1 t0 rc=0; shift; t0=$(date +%s.%N)
  "$@" > "$out/$name.log" 2>&1 || rc=$?
  printf '%s\t%s\t%s\t%s\n' "$name" "$t0" "$(date +%s.%N)" "$rc" >> "$steps"
  return $rc
}
for s in "$@"; do
  case $s in
    image-1) step image-1 image 1 DATA 10 ;;
    solve-1) step solve-1 solve 1 ;;
    image-2) step image-2 image 2 CORRECTED_DATA 6 ;;
    solve-2) step solve-2 solve 2 ;;
    image-3) step image-3 image 3 CORRECTED_DATA 6 -no-update-model-required "${last[@]}" ;;
    *) echo "step $s"; exit 2 ;;
  esac
done
