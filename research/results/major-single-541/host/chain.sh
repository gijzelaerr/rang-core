#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# #541 host run on nash: GeMClean -major-iteration-mode single and dual (default) on
# #430 R0 arm Q's run.ms (copied), with cause/Q37single's argv apart from the imager
# swap (GeMClean form taken from arm R's recorded final_image argv), then the
# flux-cause.md measures against Q37single (WSClean 3.7 single), Q's img-3 (WSClean 3.7
# dual) and K. #430's run root is only read. One shared heavy_lock hold:
#   python3 ~/Github/rang/tools/heavy_lock.py run --slots 16 --mem 64 -- \
#     nice -n 19 ionice -c3 bash chain.sh RUN_ROOT
set -euo pipefail
RR=$(realpath "$1"); cd "$RR"
X=$HOME/rang-data/outputs/20261214-caracal-compare-R0/runs        # read only
H=$RR/src/research/results; S65=$H/selfcal-caracal-65; F65=$H/flux-gap-65; CO=$H/cubical-oracle
V=$RR/venv; PY=$V/bin/python; BPY=$RR/bdsf-venv/bin/python; P=$RR/post; mkdir -p "$P" "$RR/logs"
export OMP_NUM_THREADS=16 OPENBLAS_NUM_THREADS=16 MKL_NUM_THREADS=16 RAYON_NUM_THREADS=16 NUMBA_CACHE_DIR=$RR/numba-cache
export CARGO_TARGET_DIR=$RR/target CARGO_BUILD_JOBS=16
T() { local n=$1; shift; echo "$(date --iso-8601=seconds) start $n"; /usr/bin/time -v -o "$RR/logs/$n.time" "$@" > "$RR/logs/$n.log" 2>&1; echo "$(date --iso-8601=seconds) end $n"; }
# 1. build (flux-gap-65/build.sh)
if [ ! -f "$V/BUILD_COMMIT" ]; then
  T build bash "$F65/build.sh" "$RR/src" "$V"
fi
# 2. input: a copy of Q's run.ms (the MS Q37single and Q's img-3 read)
if [ ! -f "$RR/run.ms.ok" ]; then
  T copy cp -a "$X/Q/run.ms" "$RR/run.ms"; touch "$RR/run.ms.ok"
fi
# 3. GeMClean, single then dual (default): R's final_image argv, Q's MS, -save-masks
gem() {  # NAME [mode args]
  local n=$1; shift; mkdir -p "$RR/$n"
  T "$n" "$PY" -m rang.gemclean -name "$RR/$n/img" -size 4096 4096 -scale 2asec \
    -weight briggs 0.0 -niter 1000000 -gain 0.1 -mgain 0.9 -auto-threshold 0.5 -j 16 \
    -wgridder-accuracy 0.0001 -channels-out 3 -join-channels -fit-spectral-pol 2 \
    -auto-mask 6.0 -data-column CORRECTED_DATA -field 0 -no-update-model-required \
    -memory-limit 48 -no-mf-weighting -padding 1.3 -save-masks "$@" "$RR/run.ms"
}
[ -f "$RR/Gs/img-MFS-image.fits" ] || gem Gs -major-iteration-mode single
[ -f "$RR/Gd/img-MFS-image.fits" ] || gem Gd
# 4. measures (post.sh pair; PyBDSF on our images only)
kdir=$(ls -d "$X"/K/output/continuum/image_* | sort -V | tail -1)
pre_K=$(ls "$kdir"/*-MFS-image.fits | head -1); pre_K=${pre_K%-MFS-image.fits}
pre_Gs=$RR/Gs/img; pre_Gd=$RR/Gd/img; pre_Ws=$X/cause/Q37single/img; pre_Wd=$X/Q/out/img-3
cat_Gs=$P/cat-Gs.json; cat_Gd=$P/cat-Gd.json; cat_Ws=$X/cause/Q37single/cat.json
cat_Wd=$X/post/cat-Q.json; cat_K=$X/post/cat-K.json
for g in Gs Gd; do
  p=pre_$g; [ -f "$P/cat-$g.json" ] || T "bdsf-$g" "$BPY" "$F65/flux.py" bdsf "${!p}" "$P/cat-$g.json"
done
pair() {  # a b
  local a=$1 b=$2 pa=pre_$1 pb=pre_$2 ca=cat_$1 cb=cat_$2
  "$PY" "$S65/score.py" final "${!pa}" "${!pb}" "$X/post/sources.json" "$P/final-$a-$b.json"
  "$PY" "$F65/flux.py" pair "${!pa}" "${!pb}" "$P/final-$a-$b.json" "$P/flux-$a-$b.json"
  "$PY" "$F65/flux.py" bdsf-ratio "$P/flux-$a-$b.json" "${!ca}" "${!cb}" "$P/bdsf-$a-$b.json"
  "$PY" "$CO/imgdiff.py" "${!pa}" "${!pb}" "$P/diff-$a-$b.json"
}
export -f pair; export P X PY S65 F65 CO pre_K pre_Gs pre_Gd pre_Ws pre_Wd cat_Gs cat_Gd cat_Ws cat_Wd cat_K
for ab in "Gs Ws" "Gd Wd" "Gs K" "Gd K" "Gs Gd" "Ws Wd"; do
  set -- $ab; [ -f "$P/diff-$1-$2.json" ] || T "pair-$1-$2" bash -c 'pair "$@"' _ "$1" "$2"
done
T diag "$PY" "$RR/src-host/diag.py" "$pre_Gs" "$pre_Gd" "$pre_Ws" "$pre_Wd" "$pre_K" "$P/diag.json"
echo "$(date --iso-8601=seconds) CHAIN-DONE"
