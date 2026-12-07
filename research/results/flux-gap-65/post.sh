#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# flux-gap-65 measures (research/flux-gap-65.md section 4): flux.py on the main
# pair (R, O-ws) and the cross-imaging pairs, PyBDSF (M5) on R and O-ws.
# Run inside a heavy_lock hold (4 slots). Writes $R/flux/.
set -euo pipefail
H=$(dirname "$(realpath "$0")")
R=${RUN_ROOT:-$HOME/rang-data/outputs/20261207-flux-gap-65}
B=${BUILD:-$HOME/Build/tmp/20261207-flux-gap-65}
PY=$B/venv/bin/python
SRC=$H/../selfcal-caracal-65/runs/score/cut1/final-vs-Ows.json
F=$R/flux; mkdir -p "$F"
r=$(echo "$R"/runs/c1-R/out/run/selfcal/*/final)/image
o=$R/runs/c1-Ows/out/img-3
xg=$R/cross/Xg/image
xw=$R/cross/Xw/img-3
$PY "$H/flux.py" pair "$r" "$o" "$SRC" "$F/main.json"
for p in "R-Xw:$r:$xw" "Xg-O:$xg:$o" "R-Xg:$r:$xg" "Xw-O:$xw:$o"; do
  IFS=: read -r name a b <<< "$p"
  [ -f "$a-MFS-image.fits" ] && [ -f "$b-MFS-image.fits" ] && \
    $PY "$H/flux.py" pair "$a" "$b" "$SRC" "$F/$name.json"
done
BPY=$B/bdsf-venv/bin/python  # PyBDSF 1.14.1 fails under numpy 2.5; build.sh makes this venv
$BPY "$H/flux.py" bdsf "$r" "$F/bdsf-R.json"
$BPY "$H/flux.py" bdsf "$o" "$F/bdsf-O.json"
$BPY "$H/flux.py" bdsf-ratio "$F/main.json" "$F/bdsf-R.json" "$F/bdsf-O.json" "$F/bdsf-ratio.json"
echo "post done"
