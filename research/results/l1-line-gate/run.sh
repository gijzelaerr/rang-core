#!/bin/bash
# SPDX-License-Identifier: MIT
# Gate L-1 local oracle rows on nash: the run plan of README.md section 2.
# Usage: bash run.sh PHASE   (cut l5 l7 frame l6 l4 l8 l12 l12z l1), in order.
# Each job goes through nash.sh job (heavy lock, nice 19, ionice -c3, time -v).
# Phases refuse to overwrite; nothing is deleted here.
set -euo pipefail
R=$HOME/rang-data/outputs/20261214-l1-oracle
SRC=/home/gijs/rang-data/outputs/dev-img-eso-src/eso137-lband-B.ms
S=$R/scripts
J=(bash "$S/nash.sh" job)
PY=$R/venv-rang/bin/python
RC=$R/venv-rang/bin/rang-core
CPY=$R/venv-casa/bin/python
CMP=("$PY" "$S/compare.py")
CASA=("$CPY" "$S/casa_ops.py")
NICE=(nice -n 19 ionice -c3)
W=$R/work
O=$R/results
FIT='0:0~36;46~95'
GRID=(--nchan 94 --start 1353.2783203125MHz --width 1.671875MHz)
IMG=(-size 2048 2048 -scale 1.5asec -weight briggs 0.5 -niter 0 -data-column DATA -field 1 -j 8)
WSX=(-gridder wgridder -no-min-grid-resolution -wgridder-accuracy 1e-6 -pol I -no-update-model-required)
CONTSUB=$HOME/rang-data/oracles/contsub-1.0.5/contsub_1.0.5.sif
mkdir -p "$W" "$O"
fresh() { for p in "$@"; do [ ! -e "$p" ] || { echo "$p exists" >&2; exit 1; }; done; }
copy() { fresh "$2"; "${NICE[@]}" cp -a "$1" "$2"; }
case $1 in
cut)
  fresh "$R/in/cut.ms"; mkdir -p "$R/in"
  "${J[@]}" cut 4 24 -- "${CASA[@]}" cut "$SRC" "$R/in/cut.ms" 296~391 ;;
l5)
  copy "$R/in/cut.ms" "$W/l5-rang.ms"
  "${J[@]}" l5-rang 2 8 -- "$RC" line subtract "$W/l5-rang.ms"
  "${J[@]}" l5-score 2 40 -- "${CMP[@]}" l5 "$R/in/cut.ms" "$W/l5-rang.ms" "$O/l5.json" ;;
l7)
  copy "$W/l5-rang.ms" "$W/l7-rang.ms"
  "${J[@]}" l7-rang 4 16 -- "$RC" line uvcontsub "$W/l7-rang.ms" --fitspw "$FIT" --fitorder 1
  fresh "$W/l7-casa.ms"
  "${J[@]}" l7-casa 4 24 -- "${CASA[@]}" uvcontsub "$W/l5-rang.ms" "$W/l7-casa.ms" "$FIT"
  "${J[@]}" l7-score 2 48 -- "${CMP[@]}" l7 "$W/l7-rang.ms" "$W/l7-casa.ms" "$O/l7.json" ;;
frame)
  "${J[@]}" frame 1 8 -- "${CMP[@]}" frame "$W/l7-rang.ms" "$O/l6-frame.json" ;;
l6)
  for interp in nearest linear; do
    k=${interp:0:1}
    fresh "$W/l6$k-rang.ms" "$W/l6$k-casa.ms"
    "${J[@]}" l6$k-rang 4 24 -- "$RC" line regrid "$W/l7-rang.ms" "$W/l6$k-rang.ms" \
      --outframe BARY "${GRID[@]}" --interpolation "$interp" --datacolumn corrected
    "${J[@]}" l6$k-casa 4 24 -- "${CASA[@]}" regrid "$W/l7-rang.ms" "$W/l6$k-casa.ms" "$interp" \
      94 1353.2783203125MHz 1.671875MHz
    "${J[@]}" l6$k-score 2 64 -- "${CMP[@]}" l6 "$W/l7-rang.ms" "$W/l6$k-rang.ms" "$W/l6$k-casa.ms" \
      "$interp" "$O/l6-$interp.json"
  done ;;
l4)
  copy "$R/in/cut.ms" "$W/l4.ms"
  mkdir -p "$W/l4-src" "$W/l4-tmp"
  "${J[@]}" l4-model 8 32 -- wsclean "${WSX[@]}" -size 2048 2048 -scale 1.5asec -weight briggs 0.5 \
    -channels-out 4 -niter 5000 -mgain 0.8 -auto-threshold 3 -data-column CORRECTED_DATA -field 1 \
    -j 8 -temp-dir "$W/l4-tmp" -name "$W/l4-src/m" "$W/l4.ms"
  "${J[@]}" l4-rang 8 24 -- "$RC" line transfer-model "$W/l4.ms" --name "$W/l4-src/m" --field 1 \
    --channels-out 4
  "${J[@]}" l4-wsclean 8 24 -- wsclean -predict -gridder wgridder -no-min-grid-resolution \
    -wgridder-accuracy 1e-6 -pol I -size 2048 2048 -scale 1.5asec -channels-out 4 -field 1 -j 8 \
    -model-column MODEL_WSCLEAN -temp-dir "$W/l4-tmp" -name "$W/l4-src/m" "$W/l4.ms"
  "${J[@]}" l4-score 2 48 -- "${CMP[@]}" l4 "$W/l4.ms" 1 "$O/l4.json" ;;
l8)
  fresh "$W/l8"; mkdir -p "$W/l8/rang" "$W/l8/ws" "$W/l8/tmp"
  "${J[@]}" l8-rang 8 40 -- "$RC" line image "$W/l6n-rang.ms" --name "$W/l8/rang/g" --batch 16 -- "${IMG[@]}"
  "${J[@]}" l8-wsclean 8 40 -- wsclean "${WSX[@]}" "${IMG[@]}" -channels-out 94 -make-psf \
    -temp-dir "$W/l8/tmp" -name "$W/l8/ws/w" "$W/l6n-rang.ms"
  "${J[@]}" l8-score 1 16 -- "${CMP[@]}" l8 "$W/l8/rang/g" "$W/l8/ws/w" 94 "$O/l8.json" ;;
l12)
  fresh "$W/l12"; mkdir -p "$W/l12"
  "${J[@]}" l12-cube 1 16 -- "$RC" line cube "$W/l8/rang/g" --kind dirty --ms "$W/l6n-rang.ms" \
    --drop-stokes -o "$W/l12/cube.fits"
  for seg in 4000 1000; do
    "${J[@]}" l12-rang-$seg 4 32 -- "$RC" line imcontsub "$W/l12/cube.fits" --order 3 \
      --segments $seg --seed 0 --prefix "$W/l12/rang-$seg"
    "${J[@]}" l12-contsub-$seg 1 32 -- apptainer exec --bind "$W/l12" --bind "$S" "$CONTSUB" \
      /venv/bin/python "$S/contsub_seeded.py" "$W/l12/cube.fits" "$W/l12/contsub-$seg" 3 $seg 0 || true
    if [ -e "$W/l12/contsub-$seg-line.fits" ]; then
      "${J[@]}" l12-score-$seg 1 24 -- "${CMP[@]}" l12 "$W/l12/rang-$seg-line.fits" \
        "$W/l12/contsub-$seg-line.fits" "$O/l12-$seg.json"
    fi
  done ;;
l12z)
  # README section 6: L12 at 1,000 km/s, arms O' (contsub, zero-width draws answered by 0)
  # and F (SciPy FITPACK, contsub's knots, no jitter), against rang's line cube of l12.
  [ -e "$W/l12/rang-1000-line.fits" ] || { echo "run l12 first"; exit 1; }
  rm -f "$W/l12"/contsubz-1000-* "$W/l12"/fitpack-1000-*
  "${J[@]}" l12-contsubz-1000 1 32 -- apptainer exec --bind "$W/l12" --bind "$S" "$CONTSUB" \
    /venv/bin/python "$S/contsub_seeded.py" "$W/l12/cube.fits" "$W/l12/contsubz-1000" 3 1000 0 zero-width
  "${J[@]}" l12-fitpack-1000 1 32 -- apptainer exec --bind "$W/l12" --bind "$S" "$CONTSUB" \
    /venv/bin/python "$S/fitpack_l12.py" "$W/l12/cube.fits" "$W/l12/fitpack-1000" 3 1000
  "${J[@]}" l12-score-1000z 1 24 -- "${CMP[@]}" l12 "$W/l12/rang-1000-line.fits" \
    "$W/l12/contsubz-1000-line.fits" "$O/l12-1000-contsubz.json"
  "${J[@]}" l12-score-1000f 1 24 -- "${CMP[@]}" l12 "$W/l12/rang-1000-line.fits" \
    "$W/l12/fitpack-1000-line.fits" "$O/l12-1000-fitpack.json" ;;
l1)
  copy "$R/in/cut.ms" "$W/l1-rang.ms"
  copy "$R/in/cut.ms" "$W/l1-casa.ms"
  "${J[@]}" l1-rang 1 24 -- "${CMP[@]}" l1apply "$W/l1-rang.ms" 0
  "${J[@]}" l1-casa 2 16 -- "${CASA[@]}" flaghi "$W/l1-casa.ms" J1939-6342 '0:1419.8~1421.3MHz'
  "${J[@]}" l1-score 2 32 -- "${CMP[@]}" l1 "$R/in/cut.ms" "$W/l1-rang.ms" "$W/l1-casa.ms" "$O/l1.json" ;;
*) echo "unknown phase $1" >&2; exit 2 ;;
esac
