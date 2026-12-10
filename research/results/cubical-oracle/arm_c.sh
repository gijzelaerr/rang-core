#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# cubical-oracle (research/cubical-oracle.md): arm C, CARACal's selfcal
# sequence (cal_niter 2) as #65's oracle_arm.sh runs it, with WSClean 3.7 and
# the argv of oracle_arm.sh, but the solver is CubiCal f-slope as CARACal
# 1.2.2 ships it (cubical_solve.sh) instead of QuartiCal delay_and_offset.
# Before each solve the MS is copied (snap-1.ms, snap-2.ms: DATA, the round's
# MODEL_DATA and FLAG as CubiCal sees them), so the other solvers can be run
# on the same inputs (side_solves.sh).
# Usage: [ONLY="step ..."] arm_c.sh BASE_MS RUN_DIR WEIGHT [SIZE CELL SOLINT CHUNK]
# Steps already done (rc 0 in out/steps.tsv) are skipped; ONLY runs just those named.
set -euo pipefail
H=$(dirname "$(realpath "$0")")
S65=$H/../selfcal-caracal-65
base=$(realpath "$1"); run=$2; wcol=$3
size=${4:-4096}; cell=${5:-2asec}; solint=${6:-120}; chunk=${7:-240}
mkdir -p "$run"; run=$(realpath "$run"); out=$run/out; mkdir -p "$out"
O=$HOME/rang-data/oracle-images
CASA=$O/rang-o-casa_6.7.6.14.sif
PY=${PY:-$HOME/rang-data/oracles/rang-nash/venv-baseline/bin/python}
export OMP_NUM_THREADS=16 OPENBLAS_NUM_THREADS=16 MKL_NUM_THREADS=16
export NUMBA_CACHE_DIR=$run/numba-cache
mkdir -p "$NUMBA_CACHE_DIR"
ms=$run/run.ms
[ -d "$ms" ] || "$PY" "$S65/prep.py" arm "$base" "$ms" > "$run/prep.out"
steps=$out/steps.tsv; touch "$steps"
step() {  # name, command...
  local name=$1; shift
  grep -q "^$name	.*	0$" "$steps" && return 0
  if [ -n "${ONLY:-}" ] && [[ " $ONLY " != *" $name "* ]]; then return 0; fi
  local t0; t0=$(date +%s.%N)
  local rc=0
  /usr/bin/time -v -o "$out/$name.time" bash -c '"$@"' _ "$@" > "$out/$name.log" 2>&1 || rc=$?
  printf '%s\t%s\t%s\t%s\n' "$name" "$t0" "$(date +%s.%N)" "$rc" >> "$steps"
  return $rc
}
image() {  # k column automask
  ( cd "$out" && apptainer exec "$CASA" wsclean -name "$out/img-$1" \
      -field 3 -data-column "$2" -weight briggs 0 -size "$size" "$size" -padding 1.3 \
      -scale "$cell" -niter 1000000 -gain 0.1 -mgain 0.9 -pol I \
      -channels-out 3 -join-channels -auto-threshold 0.5 -auto-mask "$3" \
      -fit-spectral-pol 2 -save-source-list -no-mfs-weighting \
      -nwlayers-factor 3 -j 16 -abs-mem 100 -parallel-gridding 1 "$ms" )
}
snap() { [ -d "$run/snap-$1.ms" ] || cp -r "$ms" "$run/snap-$1.ms"; }
solve() { "$H/cubical_solve.sh" "$ms" "$out/cubical-$1" "$1" "$solint" "$chunk" "$wcol"; }
export -f image snap solve
export out size cell ms CASA run solint chunk wcol H
step image-1 image 1 DATA 10
step snap-1 snap 1
step solve-1 solve 1
step image-2 image 2 CORRECTED_DATA 6
step snap-2 snap 2
step solve-2 solve 2
step image-3 image 3 CORRECTED_DATA 6
