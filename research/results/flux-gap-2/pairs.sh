#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# flux-gap-2: flux-gap-65's flux.py on pairs of image prefixes (first plays R,
# second O*). Run inside a heavy_lock hold. Usage: pairs.sh NAME:PRE_A:PRE_B ...
set -euo pipefail
R=${RUN_ROOT:-$HOME/rang-data/outputs/20261209-flux-gap-2}
PY=${PY:-$HOME/rang-data/oracles/rang-nash/venv-native/bin/python}
H=$R/h; SRC=$H/selfcal-caracal-65/runs/score/cut1/final-vs-Ows.json
mkdir -p "$R/flux"
for p in "$@"; do
  IFS=: read -r name a b <<< "$p"
  $PY "$H/flux-gap-65/flux.py" pair "$R/$a" "$R/$b" "$SRC" "$R/flux/$name.json"
  echo "$name $(python3 -c "import json,sys;d=json.load(open(sys.argv[1]));print(d['outcome'],round(d['M0_median_ratio'],4),round(d['M1_median_ratio'],4),round(1e6*d['median_dF_jy'],1),[round(1e6*x,1) for x in d['I_null_jy']],round(1e6*d['blank_dF_robust_sd_jy'],1),{k:round(1e6*v,1) for k,v in d['median_dterm_jy'].items()},round(1e6*d['rms_R'],2),round(1e6*d['rms_O'],2))" "$R/flux/$name.json")"
done
