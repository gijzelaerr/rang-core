#!/bin/bash
# SPDX-License-Identifier: MIT
# Section 10 step 3: amendment 16's post-one.sh (post.sh's Q scores: PyBDSF, gains, Q1) for one
# round, with this amendment's run root and its own copy of the R0s input as K. Unchanged otherwise.
# Usage: post-q.sh NAME      in a shared 16-slot hold
set -euo pipefail
n=$1
T=/home/gijs/rang-data/outputs/20261223-wsc38/q
OLD=/home/gijs/rang-data/outputs/20261216-caracal-compare-R0s/runs
H=$(cd "$(dirname "$(realpath "$0")")/../../caracal-compare-430" && pwd)
S=/home/gijs/rang-data/outputs/20261214-caracal-compare-S0
export PY=$S/venv/bin/python BPY=$S/bdsf-venv/bin/python
root=$T/post-$n; P=$root/post
[ -f "$P/steps.tsv" ] || {
  mkdir -p "$P"
  ln -s "$T/K" "$root/K"; ln -s "$T/$n" "$root/Q"
  cp "$OLD/post/cat-K.json" "$OLD/post/sources.json" "$OLD/post/K.npz" "$P/"
  cp "$H/R0s/post/bounds.json" "$P/bounds.json"
  for s in cat-K sources gains-K q1-K pair-Q-K freeze; do
    printf '%s\t0\t0\t0\n' "$s" >> "$P/steps.tsv"
  done
}
"$H/post.sh" R0s "$root" kq
