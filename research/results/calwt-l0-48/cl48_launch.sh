#!/bin/bash
# SPDX-License-Identifier: MIT
# wait for the extension build, then run one block driver
R=$HOME/rang-data/outputs/20261205-calwt-l0-48
WT=$HOME/Worktrees/rang/calwt-l0-48
until $WT/.venv/bin/python -c "import rang._core, rang.initweights" 2>/dev/null; do sleep 60; done
bash $WT/research/results/calwt-l0-48/cl48_driver.sh "$1" > $R/driver-$1.out 2>&1
echo "exit $?" >> $R/driver-$1.out
