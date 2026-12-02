#!/bin/bash
# SPDX-License-Identifier: MIT
set -u
S=D:/rang/tmp/20261202-selfcal-sensitivity
cd C:/Users/gijsm/Worktrees/rang/p10-default
PY=.venv/Scripts/python; R=research/results/selfcal-sensitivity; A="$PY $R/arms.py"
G=$(for i in 1 2 3 4; do echo G:7.6e-7:$i; done)
echo "start $(date -Is)"
$PY $R/image_stage.py $S/off $S/work/img
$A $S/off $S/runs-image off $G --argv-json $S/work/img/argv.json --ms $S/work/img/dev-smoke.ms
echo "3k $(date -Is)"
$A $S/off $S/runs-3k off $G --argv-json $R/argv3k.json --ms $S/cut3k.ms
echo "end $(date -Is)"
