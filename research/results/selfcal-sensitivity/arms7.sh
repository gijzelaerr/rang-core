#!/bin/bash
# SPDX-License-Identifier: MIT
set -u
S=D:/rang/tmp/20261202-selfcal-sensitivity
cd C:/Users/gijsm/Worktrees/rang/p10-default
R=research/results/selfcal-sensitivity; A=".venv/Scripts/python $R/arms.py"
$A $S/off $S/runs-diag-image off --argv-json $S/work/img/argv.json --ms $S/work/img/dev-smoke.ms --exe $S/gemclean-diag2.exe
$A $S/off $S/runs-diag-3k off --argv-json $R/argv3k.json --ms $S/cut3k.ms --exe $S/gemclean-diag2.exe
echo "end $(date -Is)"
