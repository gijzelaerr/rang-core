#!/bin/bash
# SPDX-License-Identifier: MIT
set -u
S=D:/rang/tmp/20261202-selfcal-sensitivity
cd C:/Users/gijsm/Worktrees/rang/p10-default
A=".venv/Scripts/python research/results/selfcal-sensitivity/arms.py"
G=$(for i in 1 2 3 4 5 6 7 8; do echo G:7.6e-7:$i; done)
echo "start $(date -Is)"
$A $S/off $S/runs off --suffix=-again
$A $S/off $S/runs off $G "col:$S/on/dev-smoke.ms" "--extra=-multiscale-gain 0.19" --suffix=-g19
RANG_DIAG_TIE=1e-9 $A $S/off $S/runs-diag off $G "col:$S/on/dev-smoke.ms" --exe $S/gemclean-diag.exe --suffix=-tie
echo "end $(date -Is)"
