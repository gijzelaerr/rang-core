# SPDX-License-Identifier: MIT
# Regenerate D's 1GC corrected data on the copy (D's MS dropped CORRECTED_1GC on 2026-12-01,
# R/drop-corrected.json): flags before D's apply, D's calibrate tables, current main's apply stage.
# Not a profile target; its stage time and procmon are kept as a by-product.
set -u
. ~/rang-data/outputs/20261209-profile-full/common.sh
SRC=~/rang-data/outputs/uhf-gate-20261126/D/R/rang-run
O=${O:-$R/apply}; mkdir -p $O; cd $O; : > notes.txt
restore rang_apply_20261128T035447Z
rm -rf run; mkdir -p run
cp -a $SRC/calibrate run/
sed -i "s#/home/gijs/rang-data/outputs/uhf-gate-20261126/D/1752418159.ms.rang-run/#$O/run/#g" run/calibrate/summary.json
python3 - <<PY
import json
s = json.load(open("$SRC/state.json"))
s["ms"] = "$MS"
s["config_path"] = "$O/cfg.yaml"
s["stages"] = {k: v for k, v in s["stages"].items() if k in ("flag", "calibrate")}
json.dump(s, open("run/state.json", "w"), indent=1)
PY
sed 's#^  strategy: firstpass_UHF.yaml#  strategy: '$R'/D/cfg/firstpass_UHF.yaml#; s#^  stages: .*#  stages: [apply]#' $R/D/cfg/uhf-dev.yaml > cfg.yaml
grep -c "$O/run/calibrate" run/calibrate/summary.json >> notes.txt
evict
launch 15 $V/rang-core apply cfg.yaml $MS --run-dir run
