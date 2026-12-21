#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# caracal-compare-430: the measures of section 4 for one row (cubical-oracle's post.sh
# and #65's scorer, per arm pair). Run inside a heavy_lock hold (16 slots).
# Usage: post.sh ROW RUN_ROOT STAGE
#   STAGE kq   after K and Q, before R: sources from K alone, Q1 of K and Q, the
#              Q-K pair, then bounds.py freeze (FLOOR: R0's bounds.json bounds as the
#              floor of R1-R3; commit bounds.json before R runs)
#   STAGE r    after R: the R-K and R-Q pairs, then bounds.py read against K and Q
#   Row upstream R (amendment 13.2, R3: no K; the bounds are R0s's, copied to
#   post/bounds.json by the chain, never frozen here):
#   STAGE q    after Q, before R's selfcal: sources from Q alone (cat-Q), Q1 of Q with
#              the mask of Q.npz alone, on R/target.ms
#   STAGE rq   after R: the R-Q pair, then bounds.py read against Q
# Writes RUN_ROOT/post/. Q1 per arm: a score MS from the arm's own selfcal input
# (K and Q: K/target-flagged.ms; R: R/target.ms, or K's on R0) with every cell whose
# gain is invalid in K or Q flagged (the comparators' mask, fixed before R exists).
set -euo pipefail
source "$(dirname "$(realpath "$0")")/common.sh"
r=$1; root=$(realpath "$2"); stage=$3
P=$root/post; mkdir -p "$P"; out=$P; steps=$P/steps.tsv
exec > >(tee -a "$P/post.log") 2>&1
echo "$(date --iso-8601=seconds) post $stage harness $(git -C "$H" rev-parse HEAD)"
wsc() { apptainer exec "$CASA" wsclean "$@"; }
kind=$(row "$r" kind); size=$(row "$r" img_npix); solint=$(row "$r" solint)
cell=$(row "$r" dev.selfcal.img_cell); cell=${cell:-1.3}asec
# Final image prefixes (CARACal's selfcal: the last continuum/image_N, found on the smoke).
up=$(row "$r" upstream)
if [ "$up" = K ]; then
  kdir=$(ls -d "$root"/K/output/continuum/image_* | sort -V | tail -1)
  pre_K=$(ls "$kdir"/*-MFS-image.fits | head -1); pre_K=${pre_K%-MFS-image.fits}
  masks="$P/K.npz $P/Q.npz"
else
  pre_K=; masks="$P/Q.npz"   # amendment 13.2: the Q1 mask from Q alone
fi
pre_Q=$root/Q/out/img-3
pre_R=$(echo "$root"/R/selfcal/selfcal/*/final/*-MFS-image.fits); pre_R=${pre_R%-MFS-image.fits}  # as #65 score_all.sh final_of
kbase=$root/K/target-flagged.ms
[ "$up" = R ] && kbase=$root/R/target.ms   # the comparators' base: Q's selfcal input
rbase=$([ "$kind" = full ] && echo "$root/R/target.ms" || echo "$kbase")
gains() {  # arm -> $P/<arm>.npz (score.py gains file)
  case $1 in
    K) g=$(find "$root/K/output" -name '*g-delay-gains-2-*.parmdb' | head -1)
       apptainer exec "$CARACAL_IMAGES/stimela_cubical_1.7.8-dev.sif" /opt/venv/bin/python \
         "$CO/cubical_export.py" "$g" "$P/K-export.npz"
       "$PY" "$CO/cubical_npz.py" "$P/K-export.npz" "$solint" "$kbase" "$P/K.npz" ;;
    Q) "$PY" "$S65/score.py" gains Q "$root/Q/out/gains-2.qc" "$solint" "$kbase" "$P/Q.npz" ;;
    R) st=$(echo "$root"/R/selfcal/selfcal/*/round-2/gains.qc)
       "$PY" "$S65/score.py" gains R "$st" "$solint" "$rbase" "$P/R.npz" ;;
  esac
}
q1() {  # arm base -> F-<arm>.json, N-<arm>.json
  local a=$1 base=$2 sm=$P/score-$1.ms
  [ -d "$sm" ] || "$PY" "$S65/prep.py" score "$base" "$sm"
  "$PY" "$S65/score.py" mask "$sm" $masks
  pre=pre_$a
  "$PY" "$S65/score.py" expand "${!pre}" "$P/m-$a" 64 "$base"
  wsc -predict -name "$P/m-$a" -field 0 -channels-out 64 -j 16 -use-wgridder "$sm"
  rm -f "$P"/m-"$a"-00*-model.fits
  for g in F:"$P/$a.npz" N:none; do
    IFS=: read -r tag npz <<< "$g"
    "$PY" "$S65/score.py" resid "$sm" "$npz"
    wsc -name "$P/$tag-$a" -field 0 -data-column SCORE_DATA -pol I -size "$size" "$size" -scale "$cell" \
      -weight briggs 0 -niter 0 -j 16 -use-wgridder -no-update-model-required "$sm"
    "$PY" "$S65/score.py" rms "$P/$tag-$a-dirty.fits" 1.0 > "$P/$tag-$a.json"
    rm -f "$P/$tag-$a-image.fits"
  done
}
pair() {  # a b: final, flux (M1), PyBDSF, image difference
  local a=$1 b=$2 pa=pre_$1 pb=pre_$2
  "$PY" "$S65/score.py" final "${!pa}" "${!pb}" "$P/sources.json" "$P/final-$a-$b.json"
  "$PY" "$F65/flux.py" pair "${!pa}" "${!pb}" "$P/final-$a-$b.json" "$P/flux-$a-$b.json"
  "$PY" "$F65/flux.py" bdsf-ratio "$P/flux-$a-$b.json" "$P/cat-$a.json" "$P/cat-$b.json" "$P/bdsf-$a-$b.json"
  "$PY" "$CO/imgdiff.py" "${!pa}" "${!pb}" "$P/diff-$a-$b.json"
}
export -f gains q1 pair wsc
export P root masks kbase rbase pre_K pre_Q pre_R size cell solint CO S65 F65 CARACAL_IMAGES
case $stage in
  kq)
    step cat-K "$BPY" "$F65/flux.py" bdsf "$pre_K" "$P/cat-K.json"
    step cat-Q "$BPY" "$F65/flux.py" bdsf "$pre_Q" "$P/cat-Q.json"
    step sources "$PY" "$H/sources.py" "$P/cat-K.json" "$pre_K" "$P/sources.json"
    step gains-K gains K
    step gains-Q gains Q
    step q1-K q1 K "$kbase"
    step q1-Q q1 Q "$kbase"
    step pair-Q-K pair Q K
    step freeze "$PY" "$H/bounds.py" freeze "$P" "$P/bounds.json" ${FLOOR:+--floor "$FLOOR"}
    ;;
  r)
    step cat-R "$BPY" "$F65/flux.py" bdsf "$pre_R" "$P/cat-R.json"
    step gains-R gains R
    step q1-R q1 R "$rbase"
    step pair-R-K pair R K
    step pair-R-Q pair R Q
    step read-K "$PY" "$H/bounds.py" read "$P/bounds.json" "$P" K "$P/read-K.json"
    step read-Q "$PY" "$H/bounds.py" read "$P/bounds.json" "$P" Q "$P/read-Q.json"
    ;;
  q)
    [ "$up" = R ] || { echo "stage q is for a row without K"; exit 2; }
    step cat-Q "$BPY" "$F65/flux.py" bdsf "$pre_Q" "$P/cat-Q.json"
    step sources "$PY" "$H/sources.py" "$P/cat-Q.json" "$pre_Q" "$P/sources.json"
    step gains-Q gains Q
    step q1-Q q1 Q "$kbase"
    ;;
  rq)
    [ "$up" = R ] || { echo "stage rq is for a row without K"; exit 2; }
    step cat-R "$BPY" "$F65/flux.py" bdsf "$pre_R" "$P/cat-R.json"
    step gains-R gains R
    step q1-R q1 R "$rbase"
    step pair-R-Q pair R Q
    step read-Q "$PY" "$H/bounds.py" read "$P/bounds.json" "$P" Q "$P/read-Q.json"
    ;;
  *) echo "stage $stage"; exit 2 ;;
esac
echo "$(date --iso-8601=seconds) post $stage done"
