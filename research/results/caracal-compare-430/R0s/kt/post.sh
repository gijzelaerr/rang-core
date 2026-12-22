#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# caracal-compare-430 amendment 12: the section-4 measures of threaded K (arm "Kt", round 3)
# against R0s's as-shipped K (R0's K run, which R0s's K links to) and R0s's Q, without
# touching R0s's run root: its frozen post files (sources.json, K/Q gains and mask, F/N of
# K and Q, bounds.json) are copied into OUT. Q1 uses the frozen K-and-Q mask (K.npz, Q.npz).
# Usage: post.sh KT_ROOT OUT      (inside a shared heavy_lock hold, 16 slots)
set -euo pipefail
r=R0s; root=$(realpath "$1"); P=$2; mkdir -p "$P"
H=/home/gijs/Worktrees/rang/caracal-430-k-threaded/research/results/caracal-compare-430
source "$H/common.sh"
out=$P; steps=$P/steps.tsv
R0S=/home/gijs/rang-data/outputs/20261216-caracal-compare-R0s/runs
echo "$(date --iso-8601=seconds) post-kt harness $(git -C "$H" rev-parse HEAD)"
wsc() { apptainer exec "$CASA" wsclean "$@"; }
size=$(row "$r" img_npix); solint=$(row "$r" solint)
cell=$(row "$r" dev.selfcal.img_cell); cell=${cell:-1.3}asec
last() { local d; d=$(ls -d "$1"/output/continuum/image_* | sort -V | tail -1); d=$(ls "$d"/*-MFS-image.fits | head -1); echo "${d%-MFS-image.fits}"; }
pre_Kt=$(last "$root/K"); pre_K=$(last "$R0S/K"); pre_Q=$R0S/Q/out/img-3
kbase=$root/K/target-flagged.ms
for f in sources.json cat-K.json cat-Q.json F-K.json F-Q.json N-K.json N-Q.json K.npz Q.npz K-export.npz bounds.json; do
  [ -f "$P/$f" ] || cp "$R0S/post/$f" "$P/$f"
done
gains_kt() {
  g=$(find "$root/K/output" -name '*g-delay-gains-2-*.parmdb' | head -1)
  apptainer exec "$CARACAL_IMAGES/stimela_cubical_1.7.8-dev.sif" /opt/venv/bin/python \
    "$CO/cubical_export.py" "$g" "$P/Kt-export.npz"
  "$PY" "$CO/cubical_npz.py" "$P/Kt-export.npz" "$solint" "$kbase" "$P/Kt.npz"
}
gdiff() {  # raw parameter and mask agreement, then compare.py's phase/delay differences
  "$PY" - "$P/Kt-export.npz" "$P/K-export.npz" "$P/Kt.npz" "$P/K.npz" > "$P/gains-Kt-K-raw.json" <<'PYEOF'
import json, sys
import numpy as np
res = {}
for tag, a, b in (("export", sys.argv[1], sys.argv[2]), ("score", sys.argv[3], sys.argv[4])):
    A, B = np.load(a, allow_pickle=True), np.load(b, allow_pickle=True)
    for k in sorted(set(A.files) & set(B.files)):
        x, y = A[k], B[k]
        if x.shape != y.shape:
            res[f"{tag}.{k}"] = {"shape": [list(x.shape), list(y.shape)]}; continue
        if x.dtype == bool:
            res[f"{tag}.{k}"] = {"differ": int((x != y).sum()), "n": int(x.size)}
        elif np.issubdtype(x.dtype, np.number):
            m = np.isfinite(x) & np.isfinite(y)
            d = np.abs(x[m] - y[m]) if m.any() else np.array([0.0])
            res[f"{tag}.{k}"] = {"max_abs": float(d.max()), "n": int(m.sum()),
                                  "finite_differ": int((np.isfinite(x) != np.isfinite(y)).sum())}
print(json.dumps(res, indent=1))
PYEOF
  "$PY" "$CO/compare.py" "$P/gains-Kt-K-Q.json" "$kbase" Kt=cubical:"$P/Kt-export.npz" \
    K=cubical:"$P/K-export.npz" Q=qc:"$R0S/Q/out/gains-2.qc"
}
q1_kt() {
  local sm=$P/score-Kt.ms
  [ -d "$sm" ] || "$PY" "$S65/prep.py" score "$kbase" "$sm"
  "$PY" "$S65/score.py" mask "$sm" "$P/K.npz" "$P/Q.npz"
  "$PY" "$S65/score.py" expand "$pre_Kt" "$P/m-Kt" 64 "$kbase"
  wsc -predict -name "$P/m-Kt" -field 0 -channels-out 64 -j 16 -use-wgridder "$sm"
  rm -f "$P"/m-Kt-00*-model.fits
  for g in F:"$P/Kt.npz" N:none; do
    IFS=: read -r tag npz <<< "$g"
    "$PY" "$S65/score.py" resid "$sm" "$npz"
    wsc -name "$P/$tag-Kt" -field 0 -data-column SCORE_DATA -pol I -size "$size" "$size" -scale "$cell" \
      -weight briggs 0 -niter 0 -j 16 -use-wgridder -no-update-model-required "$sm"
    "$PY" "$S65/score.py" rms "$P/$tag-Kt-dirty.fits" 1.0 > "$P/$tag-Kt.json"
    rm -f "$P/$tag-Kt-image.fits"
  done
}
pair() {  # a b: final, flux (M1), PyBDSF, image difference
  local a=$1 b=$2 pa=pre_$1 pb=pre_$2
  "$PY" "$S65/score.py" final "${!pa}" "${!pb}" "$P/sources.json" "$P/final-$a-$b.json"
  "$PY" "$F65/flux.py" pair "${!pa}" "${!pb}" "$P/final-$a-$b.json" "$P/flux-$a-$b.json"
  "$PY" "$F65/flux.py" bdsf-ratio "$P/flux-$a-$b.json" "$P/cat-$a.json" "$P/cat-$b.json" "$P/bdsf-$a-$b.json"
  "$PY" "$CO/imgdiff.py" "${!pa}" "${!pb}" "$P/diff-$a-$b.json"
}
readkt() {  # amendment 12 rule: every measure within R0s's frozen bounds, all five gated
  ( cd "$H" && "$PY" -c "
import json, sys; sys.path.insert(0, '.')
import bounds as B
b = json.load(open('$P/bounds.json'))['bounds']
res = {c: B.read_against(B.measures('$P', 'Kt', c), b) for c in ('K', 'Q')}
json.dump(res, open('$P/read-Kt.json', 'w'), indent=1); print(json.dumps(res))" )
}
export -f gains_kt gdiff q1_kt pair wsc readkt
export P root kbase pre_Kt pre_K pre_Q size cell solint CO S65 F65 CARACAL_IMAGES H R0S
step cat-Kt "$BPY" "$F65/flux.py" bdsf "$pre_Kt" "$P/cat-Kt.json"
step gains-Kt gains_kt
step gdiff gdiff
step q1-Kt q1_kt
step pair-Kt-K pair Kt K
step pair-Kt-Q pair Kt Q
step read readkt
echo "$(date --iso-8601=seconds) post-kt done"
