#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# flux-gap-65: a copy of #65's score_all.sh with RUN_ROOT and BUILD as parameters.
# #65 scoring (research/selfcal-caracal-65.md section 5), the same steps for
# every arm. Usage: score_all.sh NAME KIND TAG_R TAG_O [TAG ...] [-- SCORE_OPTS]
# TAG_R is the rang run and TAG_O the oracle run of the Q2/Q3 pair; every TAG
# gets Q1. Run inside a heavy_lock hold (16 slots). Writes $R/score/NAME/.
# SCORE_OPTS (scorer checks only): --plant-phase DEG (on TAG_R's gains),
# --plant-flux F (on TAG_R's restored image).
set -euo pipefail
H=$(dirname "$(realpath "$0")")
S65=$H/../selfcal-caracal-65  # #65's unchanged prep.py, score.py, measure.py, rang_arm.sh, rang-cut.yaml
R=${RUN_ROOT:-$HOME/rang-data/outputs/20261207-flux-gap-65}
B=${BUILD:-$HOME/Build/tmp/20261207-flux-gap-65}
CASA=$HOME/rang-data/oracle-images/rang-o-casa_6.7.6.14.sif
PY=$B/venv/bin/python
name=$1; kind=$2; shift 2
tags=(); plant_phase=(); plant_flux=()
while [ $# -gt 0 ]; do
  case $1 in
    --) shift; while [ $# -gt 0 ]; do
          case $1 in
            --plant-phase) plant_phase=(--plant-phase "$2"); shift 2 ;;
            --plant-flux) plant_flux=(--plant-flux "$2"); shift 2 ;;
            *) echo "option $1"; exit 2 ;;
          esac; done ;;
    *) tags+=("$1"); shift ;;
  esac
done
case $kind in
  smoke) base=$R/smoke-base.ms; size=1024; cell=6asec; solint=16 ;;
  cut) base=$R/base.ms; size=4096; cell=2asec; solint=120 ;;
esac
S=$R/score/$name; mkdir -p "$S"
exec > >(tee -a "$S/score.log") 2>&1
echo "$(date --iso-8601=seconds) score $name ${tags[*]} harness $(git -C "$H" rev-parse HEAD)"
wsc() { apptainer exec "$CASA" wsclean "$@"; }
dirty() {  # name column pol
  wsc -name "$S/$1" -field 3 -data-column "$2" -pol "$3" -size "$size" "$size" -scale "$cell" \
    -weight briggs 0 -niter 0 -j 16 -use-wgridder -no-update-model-required \
    "$S/score.ms" > "$S/$1.log" 2>&1
}
store_of() {  # tag -> gain store of the last round
  local o=$R/runs/$1/out
  if [ -d "$o/gains-2.qc" ]; then echo "$o/gains-2.qc"
  else echo "$o"/run/selfcal/*/round-2/gains.qc; fi
}
final_of() {  # tag -> final image prefix
  local o=$R/runs/$1/out f
  if [ -f "$o/img-3-MFS-image.fits" ]; then echo "$o/img-3"
  else f=$(echo "$o"/run/selfcal/*/final/*-MFS-image.fits); echo "${f%-MFS-image.fits}"; fi
}
arm_of() { case $1 in *R*) echo R ;; *) echo O ;; esac; }

# 1. Gains on every channel and check C1, per run.
npz=()
for i in "${!tags[@]}"; do
  t=${tags[$i]}
  extra=()
  [ "$i" = 0 ] && extra=("${plant_phase[@]}")
  $PY "$S65/score.py" gains "$(arm_of "$t")" "$(store_of "$t")" "$solint" "$base" \
    "$S/$t.npz" "${extra[@]}" | tee "$S/$t-gains.json"
  $PY "$S65/score.py" c1 "$base" "$R/runs/$t/run.ms" "$S/$t.npz" "$S/$t-c1.json"
  npz+=("$S/$t.npz")
done
# 2. The score MS: every channel outside S_B flagged, then the common cell set.
if [ ! -d "$S/score.ms" ]; then
  $PY "$S65/prep.py" score "$base" "$S/score.ms"
  $PY "$S65/score.py" mask "$S/score.ms" "${npz[@]}" | tee "$S/mask.json"
fi
# 3. Thermal floor T: Stokes V of the uncorrected S_B data.
dirty T DATA V
$PY "$S65/score.py" rms "$S/T-dirty.fits" 1.0 | tee "$S/T.json"
# 4. Per run: predict its final model, then F with and without its gains.
for t in "${tags[@]}"; do
  pre=$(final_of "$t")
  # Amendment 1: the 3 model planes are linear in frequency (-fit-spectral-pol
  # 2); expanded to 64 sub-bands so the predict follows the spectrum.
  $PY "$S65/score.py" expand "$pre" "$S/m-$t" 64 "$base" | tee "$S/expand-$t.json"
  wsc -predict -name "$S/m-$t" -field 3 -channels-out 64 -j 16 -use-wgridder \
    "$S/score.ms" > "$S/predict-$t.log" 2>&1
  rm -f "$S"/m-"$t"-00*-model.fits
  $PY "$S65/score.py" resid "$S/score.ms" "$S/$t.npz"
  dirty "F-$t" SCORE_DATA I
  $PY "$S65/score.py" rms "$S/F-$t-dirty.fits" 1.0 | tee "$S/F-$t.json"
  $PY "$S65/score.py" resid "$S/score.ms" none
  dirty "N-$t" SCORE_DATA I
  $PY "$S65/score.py" rms "$S/N-$t-dirty.fits" 1.0 | tee "$S/N-$t.json"
  rm -f "$S"/F-"$t"-image.fits "$S"/N-"$t"-image.fits
done
# 5. Q2 and Q3 from the final MFS images of the pair.
$PY "$S65/score.py" final "$(final_of "${tags[0]}")" "$(final_of "${tags[1]}")" \
  "$H/../selfcal-strategy/runs/sources.json" "$S/final.json" "${plant_flux[@]}"
echo "$(date --iso-8601=seconds) score done"
