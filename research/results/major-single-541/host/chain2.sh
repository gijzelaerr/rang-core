#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# #541 host run, second hold (coordinator, 2026-12-16): branch head 0c2a486e adds
# -fast-subminor. Rebuild from it (venv2), then GeMClean single and dual with
# -fast-subminor (Gsf, Gdf) and, without it, single and dual again (Gs2, Gd2: must be
# byte-identical to chain.sh's Gs and Gd at 277f0c7e). Same argv, MS copy and measures
# as chain.sh. Usage as chain.sh: bash chain2.sh RUN_ROOT
set -euo pipefail
RR=$(realpath "$1"); cd "$RR"
X=$HOME/rang-data/outputs/20261214-caracal-compare-R0/runs        # read only
H=$RR/src2/research/results; S65=$H/selfcal-caracal-65; F65=$H/flux-gap-65; CO=$H/cubical-oracle
V=$RR/venv2; PY=$V/bin/python; BPY=$RR/bdsf-venv/bin/python; P=$RR/post; mkdir -p "$P" "$RR/logs"
export OMP_NUM_THREADS=16 OPENBLAS_NUM_THREADS=16 MKL_NUM_THREADS=16 RAYON_NUM_THREADS=16 NUMBA_CACHE_DIR=$RR/numba-cache
export CARGO_TARGET_DIR=$RR/target CARGO_BUILD_JOBS=16
T() { local n=$1; shift; echo "$(date --iso-8601=seconds) start $n"; /usr/bin/time -v -o "$RR/logs/$n.time" "$@" > "$RR/logs/$n.log" 2>&1; echo "$(date --iso-8601=seconds) end $n"; }
for i in $(seq 360); do [ -f "$RR/run.ms.ok" ] && [ -f "$RR/bdsf-venv/bin/python" ] && break; sleep 10; done
[ -f "$RR/run.ms.ok" ] || { echo "no run.ms copy"; exit 1; }
if [ ! -f "$V/BUILD_COMMIT" ]; then
  T build2 bash -c 'uv venv --python 3.12 "$2" && uv pip install --python "$2/bin/python" --index-url https://pypi.org/simple "$1" python-casacore scipy astropy && "$2/bin/python" -c "import rang.core; print(rang.core.extension().__file__)" && git -C "$1" rev-parse HEAD > "$2/BUILD_COMMIT"' _ "$RR/src2" "$V"
fi
gem() {  # NAME [mode args]
  local n=$1; shift; mkdir -p "$RR/$n"
  T "$n" "$PY" -m rang.gemclean -name "$RR/$n/img" -size 4096 4096 -scale 2asec \
    -weight briggs 0.0 -niter 1000000 -gain 0.1 -mgain 0.9 -auto-threshold 0.5 -j 16 \
    -wgridder-accuracy 0.0001 -channels-out 3 -join-channels -fit-spectral-pol 2 \
    -auto-mask 6.0 -data-column CORRECTED_DATA -field 0 -no-update-model-required \
    -memory-limit 48 -no-mf-weighting -padding 1.3 -save-masks "$@" "$RR/run.ms"
}
[ -f "$RR/Gsf/img-MFS-image.fits" ] || gem Gsf -major-iteration-mode single -fast-subminor
[ -f "$RR/Gdf/img-MFS-image.fits" ] || gem Gdf -fast-subminor
[ -f "$RR/Gs2/img-MFS-image.fits" ] || gem Gs2 -major-iteration-mode single
[ -f "$RR/Gd2/img-MFS-image.fits" ] || gem Gd2
kdir=$(ls -d "$X"/K/output/continuum/image_* | sort -V | tail -1)
pre_K=$(ls "$kdir"/*-MFS-image.fits | head -1); pre_K=${pre_K%-MFS-image.fits}
pre_Gs=$RR/Gs/img; pre_Gsf=$RR/Gsf/img; pre_Gdf=$RR/Gdf/img; pre_Ws=$X/cause/Q37single/img; pre_Wd=$X/Q/out/img-3
cat_Gs=$P/cat-Gs.json; cat_Gsf=$P/cat-Gsf.json; cat_Gdf=$P/cat-Gdf.json; cat_Ws=$X/cause/Q37single/cat.json
cat_Wd=$X/post/cat-Q.json; cat_K=$X/post/cat-K.json
for g in Gsf Gdf; do
  p=pre_$g; [ -f "$P/cat-$g.json" ] || T "bdsf-$g" "$BPY" "$F65/flux.py" bdsf "${!p}" "$P/cat-$g.json"
done
pair() {  # a b
  local a=$1 b=$2 pa=pre_$1 pb=pre_$2 ca=cat_$1 cb=cat_$2
  "$PY" "$S65/score.py" final "${!pa}" "${!pb}" "$X/post/sources.json" "$P/final-$a-$b.json"
  "$PY" "$F65/flux.py" pair "${!pa}" "${!pb}" "$P/final-$a-$b.json" "$P/flux-$a-$b.json"
  "$PY" "$F65/flux.py" bdsf-ratio "$P/flux-$a-$b.json" "${!ca}" "${!cb}" "$P/bdsf-$a-$b.json"
  "$PY" "$CO/imgdiff.py" "${!pa}" "${!pb}" "$P/diff-$a-$b.json"
}
export -f pair; export P X PY S65 F65 CO pre_K pre_Gs pre_Gsf pre_Gdf pre_Ws pre_Wd cat_Gs cat_Gsf cat_Gdf cat_Ws cat_Wd cat_K
for ab in "Gsf Ws" "Gdf Wd" "Gsf K" "Gdf K" "Gsf Gdf" "Gsf Gs"; do
  set -- $ab; [ -f "$P/diff-$1-$2.json" ] || T "pair-$1-$2" bash -c 'pair "$@"' _ "$1" "$2"
done
T diag-fs "$PY" "$RR/src-host/diag.py" "$pre_Gsf" "$pre_Gdf" "$pre_Ws" "$pre_Wd" "$pre_K" "$P/diag-fs.json"
( cd "$RR" && for d in Gs Gd; do for f in $d/*.fits $d/*.json; do b=${f#$d/}; [ -f "${d}2/$b" ] && printf '%s %s\n' "$(cmp -s "$f" "${d}2/$b" && echo same || echo DIFF)" "$f"; done; done ) > "$P/identity-277f-0c2a.txt"
kpre=${pre_K}
T srcsplit "$PY" "$RR/src-host/srcsplit.py" "$X/post/sources.json" "$P/srcsplit.json" \
  Gs="$RR/Gs/img" Gd="$RR/Gd/img" Gsf="$pre_Gsf" Gdf="$pre_Gdf" Ws="$pre_Ws" Wd="$pre_Wd" K="$kpre"
echo "$(date --iso-8601=seconds) CHAIN2-DONE"
