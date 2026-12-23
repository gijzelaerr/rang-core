#!/bin/bash
# SPDX-License-Identifier: MIT
# Section 10.4: post.sh's R scores (PyBDSF catalogue, gains, Q1) for one RF run, so that RF can
# be paired with every Q-conv run under R0s's five bounds. post.sh's own pair and read steps
# are marked done here (the pairs are q38.py's); K is this run root's copy, as post-q.sh;
# the Q1 cell mask is K's and r1-Q's, as R's own Q1 in amendment 14 and 16.3.
# Usage: post-rf.sh NAME (rF-N)    in a shared 16-slot hold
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
  ln -s "$T/K" "$root/K"; ln -s "$T/$n" "$root/R"; ln -s "$T/q37-1" "$root/Q"
  cp "$OLD/post/cat-K.json" "$OLD/post/sources.json" "$OLD/post/K.npz" "$P/"
  cp "$H/R0s/post/bounds.json" "$P/bounds.json"
  cp /home/gijs/rang-data/outputs/20261221-fair-430/post-W/post/Q.npz "$P/Q.npz"  # R's Q1 mask: r1-Q's (16.3)
  for s in pair-R-K pair-R-Q read-K read-Q; do
    printf '%s\t0\t0\t0\n' "$s" >> "$P/steps.tsv"
  done
}
"$H/post.sh" R0s "$root" r
