#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# fast-subminor-r3: RF against R, caracal-compare-430/post.sh's pair() on two final images
# (RF named `R`, R named `Q`, file names only), then bounds.py read with R3's bounds.
# Usage: rfr.sh PRE_RF PRE_R POST      (env PY, BPY; POST holds F-R/F-Q, cat-R/cat-Q, sources)
set -euo pipefail
H=$(realpath "$(dirname "$(realpath "$0")")/../caracal-compare-430")
source "$H/common.sh"
a=$1; b=$2; P=$3
"$PY" "$S65/score.py" final "$a" "$b" "$P/sources.json" "$P/final-R-Q.json"
"$PY" "$F65/flux.py" pair "$a" "$b" "$P/final-R-Q.json" "$P/flux-R-Q.json"
"$PY" "$F65/flux.py" bdsf-ratio "$P/flux-R-Q.json" "$P/cat-R.json" "$P/cat-Q.json" "$P/bdsf-R-Q.json"
"$PY" "$CO/imgdiff.py" "$a" "$b" "$P/diff-R-Q.json"
"$PY" "$H/bounds.py" read "$P/bounds.json" "$P" Q "$P/read-Q.json"
