#!/bin/bash
# SPDX-License-Identifier: MIT
# caracal-compare-430 amendment 16: post.sh's Q scores (PyBDSF, gains, Q1) for one Q run.
# As post-fair.sh: K's files and the bounds are R0s's, K's own steps are marked done.
# Usage: post-one.sh NAME      in a shared 16-slot hold
set -euo pipefail
n=$1
T=/home/gijs/rang-data/outputs/20261221-q-scatter-430
FT=/home/gijs/rang-data/outputs/20261221-fair-430
OLD=/home/gijs/rang-data/outputs/20261216-caracal-compare-R0s/runs
H=$(dirname "$(dirname "$(dirname "$(realpath "$0")")")")
S=/home/gijs/rang-data/outputs/20261214-caracal-compare-S0
export PY=$S/venv/bin/python BPY=$S/bdsf-venv/bin/python
root=$T/post-$n; P=$root/post
[ -f "$P/steps.tsv" ] || {
  mkdir -p "$P"
  ln -s "$FT/K" "$root/K"; ln -s "$T/$n" "$root/Q"
  cp "$OLD/post/cat-K.json" "$OLD/post/sources.json" "$OLD/post/K.npz" "$P/"
  cp "$H/R0s/post/bounds.json" "$P/bounds.json"
  for s in cat-K sources gains-K q1-K pair-Q-K freeze; do
    printf '%s\t0\t0\t0\n' "$s" >> "$P/steps.tsv"
  done
}
"$H/post.sh" R0s "$root" kq
