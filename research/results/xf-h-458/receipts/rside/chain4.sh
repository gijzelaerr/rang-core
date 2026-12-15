#!/bin/bash
# Issue #458 4b host run, part 2: rsolve (setjy model), rmodel, rsolve gate_rangmodel, rscore.
set -euo pipefail
R=$HOME/rang-data/outputs/20261215-xf-458
cd "$R"
export CONFIG=$HOME/rang-data/outputs/uhf-gate-20261126/H/cfg/uhf-heldout.yaml
bash "$R/nash.sh" rsolve rang gate noavg calwt noavg_calwt
bash "$R/nash.sh" rsolve casa gate noavg calwt noavg_calwt
bash "$R/nash.sh" rmodel
cp "$R/time-rsolve-rang.txt" "$R/time-rsolve-rang-setjy.txt"
bash "$R/nash.sh" rsolve rang gate_rangmodel
cp "$R/time-rsolve-rang.txt" "$R/time-rsolve-rang-rangmodel.txt"
bash "$R/nash.sh" rscore
echo "CHAIN4 DONE $(date -Is)"
