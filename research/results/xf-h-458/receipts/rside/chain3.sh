#!/bin/bash
# Issue #458 4b host run, part 1: redo copy, caltables, setjy (nash.sh), then checks.
set -euo pipefail
R=$HOME/rang-data/outputs/20261215-xf-458
cd "$R"
export CONFIG=$HOME/rang-data/outputs/uhf-gate-20261126/H/cfg/uhf-heldout.yaml
bash "$R/nash.sh" copy
bash "$R/nash.sh" caltables
bash "$R/nash.sh" setjy
echo "CHAIN3 DONE $(date -Is)"
