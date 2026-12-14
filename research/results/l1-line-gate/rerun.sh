#!/bin/bash
# SPDX-License-Identifier: MIT
# Gate L-1 (#192) rerun of rows L4, L6 (as frozen) and L8 after the fixes
# #200, #204, #208 (batch 4), and L1 with the CASA arm on spw '0:41~42'; rules
# of #192 comment 7709510890. Same run root and inputs as run.sh; a second
# clone/build at the batch-4 main commit (src2, venv-rang2), new work dir
# work2, job names suffixed r2, results *-r2.json. The WSClean L4 model images
# of the first run are reused (unchanged oracle input).
# Usage: bash rerun.sh PHASE   (src COMMIT, build, l6, l8, l4, l1), in order.
set -euo pipefail
R=$HOME/rang-data/outputs/20261214-l1-oracle
S=$R/scripts
J=(bash "$S/nash.sh" job)
PY=$R/venv-rang2/bin/python
RC=$R/venv-rang2/bin/rang-core
CPY=$R/venv-casa/bin/python
CMP=("$PY" "$S/compare.py")
CASA=("$CPY" "$S/casa_ops.py")
NICE=(nice -n 19 ionice -c3)
W=$R/work
W2=$R/work2
O=$R/results
GRID=(--nchan 94 --start 1353.2783203125MHz --width 1.671875MHz)
IMG=(-size 2048 2048 -scale 1.5asec -weight briggs 0.5 -niter 0 -data-column DATA -field 1 -j 8)
WSX=(-gridder wgridder -no-min-grid-resolution -wgridder-accuracy 1e-6 -pol I -no-update-model-required)
export RANG_HEAVY_LOCK=$HOME/rang-data/locks/heavy RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 RANG_HEAVY_NICE=19
export UV_INDEX_URL=https://pypi.org/simple UV_LINK_MODE=copy
mkdir -p "$W2" "$R/logs"
fresh() { for p in "$@"; do [ ! -e "$p" ] || { echo "$p exists" >&2; exit 1; }; done; }
copy() { fresh "$2"; "${NICE[@]}" cp -a "$1" "$2"; }
case $1 in
src)
  fresh "$R/src2"
  git clone -q https://github.com/gijzelaerr/rang-core.git "$R/src2"
  git -C "$R/src2" checkout -q "$2"
  echo "SRC2 $(git -C "$R/src2" rev-parse HEAD)" | tee "$R/logs/src2.txt" ;;
build)
  fresh "$R/venv-rang2" "$R/wheel-rang2"
  uv venv -q --python 3.12 "$R/venv-rang2"
  (cd "$R/src2" && CARGO_TARGET_DIR="$R/target" python3 "$R/src2/tools/heavy_lock.py" run --slots 8 --mem 16 -- \
     "${NICE[@]}" /usr/bin/time -v -o "$R/logs/build2.time" uv tool run --from maturin==1.16.0 \
     maturin build --release --locked --out "$R/wheel-rang2" --interpreter python3.12) > "$R/logs/build2.log" 2>&1
  uv pip install -q --python "$R/venv-rang2/bin/python" "$R"/wheel-rang2/*.whl pyyaml python-casacore astropy scipy
  "$R/venv-rang2/bin/python" -c 'import rang, rang._core; print("rang", rang.__version__)'
  uv pip freeze --python "$R/venv-rang2/bin/python" > "$R/logs/venv-rang2.freeze.txt" ;;
l6)
  # rules of #192 comment 7709510890 (2026-12-14, post hoc): CASA regrids field 1 only;
  # rang's field-1 rows are compared, WEIGHT_SPECTRUM within 1e-6 (nearest) / 1e-4 (linear)
  for interp in nearest linear; do
    k=${interp:0:1}
    fresh "$W2/l6$k-rang.ms" "$W2/l6$k-casa.ms"
    "${J[@]}" l6$k-rang-r2 4 24 -- "$RC" line regrid "$W/l7-rang.ms" "$W2/l6$k-rang.ms" \
      --outframe BARY "${GRID[@]}" --interpolation "$interp" --datacolumn corrected
    "${J[@]}" l6$k-casa-r2 4 24 -- "${CASA[@]}" regrid "$W/l7-rang.ms" "$W2/l6$k-casa.ms" "$interp" \
      94 1353.2783203125MHz 1.671875MHz 1
    "${J[@]}" l6$k-score-r2 2 64 -- "${CMP[@]}" l6 "$W/l7-rang.ms" "$W2/l6$k-rang.ms" "$W2/l6$k-casa.ms" \
      "$interp" "$O/l6-$interp-r2.json" 1
  done ;;
l4)
  copy "$R/in/cut.ms" "$W2/l4.ms"
  mkdir -p "$W2/l4-tmp"
  "${J[@]}" l4-rang-r2 8 24 -- "$RC" line transfer-model "$W2/l4.ms" --name "$W/l4-src/m" --field 1 \
    --channels-out 4
  "${J[@]}" l4-wsclean-r2 8 24 -- wsclean -predict -gridder wgridder -no-min-grid-resolution \
    -wgridder-accuracy 1e-6 -pol I -size 2048 2048 -scale 1.5asec -channels-out 4 -field 1 -j 8 \
    -model-column MODEL_WSCLEAN -temp-dir "$W2/l4-tmp" -name "$W/l4-src/m" "$W2/l4.ms"
  "${J[@]}" l4-score-r2 2 48 -- "${CMP[@]}" l4 "$W2/l4.ms" 1 "$O/l4-r2.json" ;;
l8)
  fresh "$W2/l8"; mkdir -p "$W2/l8/rang" "$W2/l8/ws" "$W2/l8/tmp"
  "${J[@]}" l8-rang-r2 8 40 -- "$RC" line image "$W2/l6n-rang.ms" --name "$W2/l8/rang/g" --batch 16 -- "${IMG[@]}"
  "${J[@]}" l8-wsclean-r2 8 40 -- wsclean "${WSX[@]}" "${IMG[@]}" -channels-out 94 -make-psf \
    -temp-dir "$W2/l8/tmp" -name "$W2/l8/ws/w" "$W2/l6n-rang.ms"
  "${J[@]}" l8-score-r2 1 16 -- "${CMP[@]}" l8 "$W2/l8/rang/g" "$W2/l8/ws/w" 94 "$O/l8-r2.json" ;;
l1)
  # CASA arm takes rang's channel list (#192 comment 7709510890); rule FLAG exact
  copy "$R/in/cut.ms" "$W2/l1-rang.ms"
  copy "$R/in/cut.ms" "$W2/l1-casa.ms"
  "${J[@]}" l1-rang-r2 1 24 -- "${CMP[@]}" l1apply "$W2/l1-rang.ms" 0
  "${J[@]}" l1-casa-r2 2 16 -- "${CASA[@]}" flaghi "$W2/l1-casa.ms" J1939-6342 '0:41~42'
  "${J[@]}" l1-score-r2 2 32 -- "${CMP[@]}" l1 "$R/in/cut.ms" "$W2/l1-rang.ms" "$W2/l1-casa.ms" "$O/l1-r2.json" ;;
*) echo "unknown phase $1" >&2; exit 2 ;;
esac
