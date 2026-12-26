#!/bin/bash
# SPDX-License-Identifier: MIT
# fast-subminor-depth: post.sh's R scores for one run, in post-rf.sh's layout (g7-nash wsc38):
# PyBDSF catalogue, gains, Q1 with K's copy in this run root and r1-Q's Q1 cell mask; post.sh's
# own pair and read steps are marked done (the pairs are fsd.py's).
# Usage: post-fsd.sh T NAME    in a shared 16-slot hold
set -euo pipefail
T=$1; n=$2
OLD=/home/gijs/rang-data/outputs/20261216-caracal-compare-R0s/runs
W38=/home/gijs/rang-data/outputs/20261223-wsc38/q
H=$(cd "$(dirname "$(realpath "$0")")/../caracal-compare-430" && pwd)
S=/home/gijs/rang-data/outputs/20261214-caracal-compare-S0
export PY=$S/venv/bin/python BPY=$S/bdsf-venv/bin/python
root=$T/post-$n; P=$root/post
[ -f "$P/steps.tsv" ] || {
  mkdir -p "$P"
  ln -s "$T/K" "$root/K"; ln -s "$T/$n" "$root/R"; ln -s "$W38/q37-1" "$root/Q"
  cp "$OLD/post/cat-K.json" "$OLD/post/sources.json" "$OLD/post/K.npz" "$P/"
  cp "$H/R0s/post/bounds.json" "$P/bounds.json"
  cp /home/gijs/rang-data/outputs/20261221-fair-430/post-W/post/Q.npz "$P/Q.npz"
  for s in pair-R-K pair-R-Q read-K read-Q; do
    printf '%s\t0\t0\t0\n' "$s" >> "$P/steps.tsv"
  done
}
"$H/post.sh" R0s "$root" r
