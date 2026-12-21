#!/bin/bash
# SPDX-License-Identifier: MIT
# caracal-compare-430 amendment 14.7: round 1's quality read with post.sh as it is.
# K's catalogue, source list and gain mask and the frozen bounds are R0s's; the steps that
# would score K are marked done, so K is not read. Run in a shared 16-slot hold.
# Usage: post-fair.sh W|V      (V only when its FITS files differ from W's)
set -euo pipefail
arm=$1
T=/home/gijs/rang-data/outputs/20261221-fair-430
OLD=/home/gijs/rang-data/outputs/20261216-caracal-compare-R0s/runs
H=$(dirname "$(dirname "$(dirname "$(realpath "$0")")")")
S=/home/gijs/rang-data/outputs/20261214-caracal-compare-S0
export PY=$S/venv/bin/python BPY=$S/bdsf-venv/bin/python
root=$T/post-$arm; P=$root/post
[ -f "$P/steps.tsv" ] || {
  mkdir -p "$P"
  ln -s "$T/K" "$root/K"; ln -s "$T/r1-Q" "$root/Q"; ln -s "$T/r1-$arm" "$root/R"
  cp "$OLD/post/cat-K.json" "$OLD/post/sources.json" "$OLD/post/K.npz" "$P/"
  cp "$H/R0s/post/bounds.json" "$P/bounds.json"
  for s in cat-K sources gains-K q1-K pair-Q-K freeze pair-R-K read-K; do
    printf '%s\t0\t0\t0\n' "$s" >> "$P/steps.tsv"
  done
}
"$H/post.sh" R0s "$root" kq
"$H/post.sh" R0s "$root" r
"$PY" "$H/../cubical-oracle/imgdiff.py" "$T/r1-Q/out/img-3" "$OLD/Q/out/img-3" "$P/diff-Qnew-Qold.json"
echo POST-DONE
