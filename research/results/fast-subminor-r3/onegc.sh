#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# fast-subminor-r3: R3's shared upstream, replayed (research/fast-subminor-r3.md, amendment 1).
# The R3 (upstream R, kind full) steps of caracal-compare-430/r.sh with R_PHASE=1gc, as
# they are there (stage copy, rang-core run with rang-r3.yaml and the e2n flag strategy,
# CASA mstransform split, CASA initweights), with the 59f73c17 build of #430 R3, and
# without the held-out step: each arm makes its own run.ms from R/target.ms with
# prep.py arm, as q.sh does. r3rf.py removes the working copy afterwards.
# Usage: onegc.sh RUN_ROOT      (env RANG_VENV, PY, CASA; RUN_ROOT/R is written)
set -euo pipefail
H=$(realpath "$(dirname "$(realpath "$0")")/../caracal-compare-430")
source "$H/common.sh"
: "${RANG_VENV:?RANG_VENV: the 59f73c17 venv}"
r=R3; root=$(realpath "$1"); run=$root/R; out=$run/out; steps=$out/steps.tsv
mkdir -p "$out"
[ "$(row "$r" kind)" = full ] && [ "$(row "$r" upstream)" = R ] || { echo "R3 is not full/upstream R"; exit 2; }
src=$(row "$r" source_ms); target=$(row "$r" fields.target)
lr=r3; id=$(basename "$src" .ms)
cat "$RANG_VENV/BUILD_COMMIT" > "$out/rang-build.txt"
ms=$run/$id.ms
[ -d "$ms" ] || step stage cp -a "$src" "$ms"
mkdir -p "$run/models"
cp "$H/rang-$lr.yaml" "$run/config.yaml"
cp "$H/mk_rfi_flagging_calibrator_fields_firstpass.yaml" "$run/"
step run bash -c "cd '$run' && '$RANG_VENV/bin/python' '$RANG_VENV/bin/rang-core' run --run-dir '$run/run' '$run/config.yaml' '$ms'"
avg=$(row "$r" chan_avg)
t=$run/target.ms
step split casa "$run" "from casatasks import mstransform; mstransform(vis='$ms', outputvis='$t', field='$target', datacolumn='corrected', chanaverage=$([ "$avg" -gt 1 ] && echo True || echo False), chanbin=$avg, keepflags=True)"
step weights casa "$run" "from casatasks import initweights; initweights(vis='$t', wtmode='ones', dowtsp=True)"
