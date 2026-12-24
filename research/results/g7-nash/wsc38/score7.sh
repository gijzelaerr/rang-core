#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# G7's scorer (unchanged) and compare38.py on named models. No lock: the caller holds one.
#   score7.sh OUTDIR REF_PREFIX "A-B C-D" LABEL=MODEL.fits ...    (one label must be GD)
set -uo pipefail
H=$(cd "$(dirname "$0")" && pwd)
. "$H/env.sh"
S=$1 ref=$2 pairs=$3; shift 3
mkdir -p "$S"
python3 -I -c 'import json,sys; print(json.dumps(dict(a.split("=",1) for a in sys.argv[1:])))' "$@" > "$S/paths.json"
export G7_MS=$R/inputs/cal.ms G7_EXAMPLES=$EX
# shellcheck disable=SC2086
/usr/bin/time -v -o "$S/score.time" "$V/bin/python" -I "$H/../g7_score.py" "$S/scores.json" "$@" \
  --check-dirty "$ref-dirty.fits" > "$S/score.log" 2>&1 \
  && "$V/bin/python" -I "$H/compare38.py" "$S/scores.json" "$S/compare.json" "$ref" $pairs > "$S/compare.md"
rc=$?
rm -f "$S"/*-exact-residual.npy
exit $rc
