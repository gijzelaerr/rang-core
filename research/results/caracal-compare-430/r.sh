#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# caracal-compare-430 arm R: rang (research/caracal-compare-430.md 2, 3.2).
# Usage: r.sh ROW RUN_ROOT      (after k.sh; RUN_ROOT/R is written)
# Full rows: a copy of the raw MS; K's calibrator flags (after K's crosscal) copied in;
# rang-core run calibrate + apply (rang-ROW.yaml); the target split and averaged with
# CASA mstransform and its weights reset with CASA initweights, the two CASA calls
# CARACal's transform__2 and prep__2 make; K's target flags copied in; B channels
# flagged; rang-core selfcal (rang-selfcal-ROW.yaml). R0: K's flagged cut, B flagged,
# selfcal.
# Row upstream R (amendment 13.2, R3): no K. rang-ROW.yaml runs rang's own flag stage too,
# no K flags are copied, and R/target.ms is both arms' selfcal input. R_PHASE=1gc stops
# after the held-out channels (run.ms), before selfcal; a second call without it goes on.
set -euo pipefail
source "$(dirname "$(realpath "$0")")/common.sh"
: "${RANG_VENV:?RANG_VENV: the venv with the rang wheel under test}"
r=$1; root=$(realpath "$2"); run=$root/R; out=$run/out; steps=$out/steps.tsv
mkdir -p "$out"
kind=$(row "$r" kind); src=$(row "$r" source_ms); target=$(row "$r" fields.target)
lr=$(echo "$r" | tr 'R' 'r'); id=$(basename "$src" .ms)
kt=$root/K/target-flagged.ms
up=$(row "$r" upstream)
cat "$RANG_VENV/BUILD_COMMIT" > "$out/rang-build.txt" 2>/dev/null || true
if [ "$kind" = full ]; then
  ms=$run/$id.ms
  [ -d "$ms" ] || step stage cp -a "$src" "$ms"
  cals=$(row "$r" fields.fcal),$(row "$r" fields.gcal)
  if [ "$up" = K ]; then
    step flags-cal "$PY" "$H/flagcopy.py" copy "$root/K/msdir/$id-cal.ms" "$ms" "$out/flags-cal.json" --fields "$cals"
  fi
  mkdir -p "$run/models"
  if [ "$(row "$r" band)" = UHF ]; then  # CARACal's own UHF 1934-638 model (rows: crosscal.set_model)
    m=$(find "$CARACAL/venv" -name '1934-collapsed-uhf-cat.txt' | head -1)
    cp "$m" "$run/models/"; sha256sum "$run/models/1934-collapsed-uhf-cat.txt" > "$out/model.sha256"
  fi
  cp "$H/rang-$lr.yaml" "$run/config.yaml"
  if [ "$up" = R ]; then  # rang's flag stage: the strategy of e2n.yaml, beside the config
    cp "$H/mk_rfi_flagging_calibrator_fields_firstpass.yaml" "$run/"
  fi
  step run bash -c "cd '$run' && '$RANG_VENV/bin/rang-core' run --run-dir '$run/run' '$run/config.yaml' '$ms'"
  avg=$(row "$r" chan_avg)
  t=$run/target.ms
  step split casa "$run" "from casatasks import mstransform; mstransform(vis='$ms', outputvis='$t', field='$target', datacolumn='corrected', chanaverage=$([ "$avg" -gt 1 ] && echo True || echo False), chanbin=$avg, keepflags=True)"
  step weights casa "$run" "from casatasks import initweights; initweights(vis='$t', wtmode='ones', dowtsp=True)"
  if [ "$up" = K ]; then
    step flags-target "$PY" "$H/flagcopy.py" copy "$kt" "$t" "$out/flags-target.json" --fields "$target"
  fi
  base=$t   # kept with B unflagged: post.sh's score MS for R
else
  base=$kt
fi
t=$run/run.ms
[ -d "$t" ] || step heldout "$PY" "$S65/prep.py" arm "$base" "$t"
if [ "${R_PHASE:-}" = 1gc ]; then exit 0; fi
cp "$H/rang-selfcal-$lr.yaml" "$run/selfcal.yaml"
step selfcal "$RANG_VENV/bin/rang-core" selfcal --run-dir "$run/selfcal" "$run/selfcal.yaml" "$t"
