#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# cubical-oracle (research/cubical-oracle.md): images of arm C against
# flux-gap-65's O-ws and R (copied into kept/): #65's Q1 for C on the same
# score MS and mask (flux-gap's Q1 rows for O-ws and R are reused), Q2/Q3
# (score.py final), flux-gap's flux.py pairs and imgdiff.py.
# Run inside a heavy_lock hold (16 slots). Writes $R/post/.
set -euo pipefail
H=$(dirname "$(realpath "$0")")
S65=$H/../selfcal-caracal-65
F65=$H/../flux-gap-65
R=${RUN_ROOT:-$HOME/rang-data/outputs/20261209-cubical}
PY=${PY:-$HOME/rang-data/oracles/rang-nash/venv-baseline/bin/python}
CASA=$HOME/rang-data/oracle-images/rang-o-casa_6.7.6.14.sif
SRC=$S65/runs/score/cut1/final-vs-Ows.json
P=$R/post; mkdir -p "$P"; K=$R/kept/score-cut1
base=$R/base.ms; c=$R/runs/C/out/img-3; o=$R/kept/Ows/out/img-3
r=$(echo "$R"/kept/R/out/run/selfcal/*/final)/image
exec > >(tee -a "$P/post.log") 2>&1
echo "$(date --iso-8601=seconds) post harness $(git -C "$H" rev-parse HEAD)"
wsc() { apptainer exec "$CASA" wsclean "$@"; }
# Q1 for C (score_all.sh steps 1, 2, 4 for one run; T and the O/R rows reused).
$PY "$H/cubical_npz.py" "$R/runs/C/side-2/cubical.npz" 120 "$base" "$P/C.npz" | tee "$P/C-gains.json"
$PY "$S65/score.py" c1 "$base" "$R/runs/C/run.ms" "$P/C.npz" "$P/C-c1.json"
if [ ! -d "$P/score.ms" ]; then
  $PY "$S65/prep.py" score "$base" "$P/score.ms"
  $PY "$S65/score.py" mask "$P/score.ms" "$K/c1-R.npz" "$K/c1-Ows.npz" "$P/C.npz" | tee "$P/mask.json"
fi
$PY "$S65/score.py" expand "$c" "$P/m-C" 64 "$base" | tee "$P/expand-C.json"
wsc -predict -name "$P/m-C" -field 3 -channels-out 64 -j 16 -use-wgridder "$P/score.ms" > "$P/predict-C.log" 2>&1
rm -f "$P"/m-C-00*-model.fits
for g in C:"$P/C.npz" none:none; do
  IFS=: read -r tag npz <<< "$g"
  name=$([ "$tag" = none ] && echo N-C || echo F-C)
  $PY "$S65/score.py" resid "$P/score.ms" "$npz"
  wsc -name "$P/$name" -field 3 -data-column SCORE_DATA -pol I -size 4096 4096 -scale 2asec \
    -weight briggs 0 -niter 0 -j 16 -use-wgridder -no-update-model-required "$P/score.ms" > "$P/$name.log" 2>&1
  $PY "$S65/score.py" rms "$P/$name-dirty.fits" 1.0 | tee "$P/$name.json"
  rm -f "$P/$name-image.fits"
done
# Q2/Q3 (C in the first role), flux.py pairs, image differences.
$PY "$S65/score.py" final "$c" "$o" "$H/../selfcal-strategy/runs/sources.json" "$P/final-C-O.json"
$PY "$F65/flux.py" pair "$c" "$o" "$SRC" "$P/flux-C-O.json"
$PY "$F65/flux.py" pair "$r" "$c" "$SRC" "$P/flux-R-C.json"
$PY "$H/imgdiff.py" "$c" "$o" "$P/diff-C-O.json"
$PY "$H/imgdiff.py" "$r" "$c" "$P/diff-R-C.json"
$PY "$H/imgdiff.py" "$r" "$o" "$P/diff-R-O.json"
echo "$(date --iso-8601=seconds) post done"
