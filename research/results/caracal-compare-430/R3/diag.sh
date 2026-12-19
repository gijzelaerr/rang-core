#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# caracal-compare-430 R3, amendment 7.3 as amendment 13.3 reads it: arm R's final
# CORRECTED_DATA imaged with WSClean 3.7 single (chain.sh's diag image), against Q only,
# with post.sh's image measures (Q1 is not re-measured). Reported, not gated.
# Usage: diag.sh RUN_ROOT
set -euo pipefail
source "$(dirname "$(realpath "$0")")/../common.sh"
root=$(realpath "$1"); P=$root/post; D=$root/diag; mkdir -p "$D"
pre_D=$D/R-wsc37s/img
pre_Q=$root/Q/out/img-3
"$BPY" "$F65/flux.py" bdsf "$pre_D" "$D/cat-Rs.json"
"$PY" "$S65/score.py" final "$pre_D" "$pre_Q" "$P/sources.json" "$D/final-Rs-Q.json"
"$PY" "$F65/flux.py" pair "$pre_D" "$pre_Q" "$D/final-Rs-Q.json" "$D/flux-Rs-Q.json"
"$PY" "$F65/flux.py" bdsf-ratio "$D/flux-Rs-Q.json" "$D/cat-Rs.json" "$P/cat-Q.json" "$D/bdsf-Rs-Q.json"
"$PY" "$CO/imgdiff.py" "$pre_D" "$pre_Q" "$D/diff-Rs-Q.json"
"$PY" "$H/bounds.py" report "$P/bounds.json" "$D" Rs Q "$D/report-Rs-Q.json"
