#!/usr/bin/env bash
# run_arm.sh BLOCK ARM: copy the cut, flag the copy with the run root venv, measure it.
set -euo pipefail
R=/home/gijs/rang-data/outputs/20261215-host-183-399
B=$1; A=$2
cd "$R"
cp -a "$B-cut.ms" "$B-$A.ms"
s=$(date +%s)
"$R/venv/bin/rang-core" flag "$B-$A.yaml" "$B-$A.ms" --run-dir "$R/run-$B-$A"
e=$(date +%s); echo "flag_wall_s $((e - s))"
"$R/venv/bin/python" measure.py "$B-$A.ms" "meas/$B-$A.json"
