#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# cubical-oracle (research/cubical-oracle.md): one CubiCal solve as CARACal
# 1.2.2's selfcal worker runs it (calibrate_cubical, gain_matrix_type Fslope,
# cal_cubical schema defaults), in the stimela image CARACal pulls
# (quay.io/stimela/cubical:1.7.8-dev, CubiCal ff219d07).
# Usage: [CUBICAL_EXTRA="..."] cubical_solve.sh MS OUT K SOLINT CHUNK WEIGHT [extra gocubical args]
#   K round number (names only); SOLINT gsols_timeslots; CHUNK
#   cal_timeslots_chunk; WEIGHT weight column (CARACal ships WEIGHT).
# Checked against the argv CARACal 1.2.2 generated on the smoke (caracal-smoke/run.log).
# Differences from the worker, all forced by running outside CARACal:
#   --sel-field 3 (the cut keeps D's FIELD table; CARACal's split renumbers
#   the target to 0), --sel-ddid 0 (the worker's spwid), --dist-ncpu NCPU
#   (default 16; the worker uses psutil.cpu_count()), --out-plots 0 and
#   --madmax-plot 0 (plots only; they take time and need a display backend).
set -euo pipefail
ms=$(realpath "$1"); out=$2; k=$3; solint=$4; chunk=$5; wcol=$6; shift 6
mkdir -p "$out"; out=$(realpath "$out")
IMG=${CUBICAL_SIF:-$HOME/rang-data/oracles/caracal-1.2.2/images/stimela_cubical_1.7.8-dev.sif}
ncpu=${NCPU:-16}
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export NUMBA_CACHE_DIR=${NUMBA_CACHE_DIR:-$out/numba-cache}
base=$(basename "$ms" .ms)
cd "$out"
apptainer exec --bind "$ms" --bind "$out" "$IMG" /opt/venv/bin/gocubical \
  --data-ms "$ms" --data-column DATA --model-list MODEL_DATA \
  --model-pa-rotate 0 --model-feed-rotate 0 --sel-field 3 --sel-ddid 0 --dist-ncpu "$ncpu" \
  --log-memory 1 --sol-jones G --sol-term-iters 50 --sel-diag 0 \
  --out-name "$out/${base}_${k}_cubical" --out-mode sc --out-plots 0 \
  --out-derotate 0 --dist-max-chunks 4 --out-casa-gaintables 0 \
  --weight-column "$wcol" --montblanc-dtype float \
  --bbc-save-to "$out/bbc-gains-$k-$base.parmdb" \
  --g-solvable 1 --g-type f-slope --g-update-type phase-diag \
  --g-time-int "$solint" --g-freq-int 0 --out-overwrite 1 \
  --g-save-to "$out/g-delay-gains-$k-$base.parmdb" \
  --g-clip-low 0.5 --g-clip-high 2.0 \
  --g-max-prior-error 0.3 --g-max-post-error 0.3 \
  --madmax-enable 1 --madmax-plot 0 --madmax-threshold 0,10 \
  --madmax-estimate corr --log-boring 1 --model-ddes never \
  --flags-apply -cubical --data-time-chunk "$chunk" --data-freq-chunk 0 ${CUBICAL_EXTRA:-} "$@"
