#!/bin/bash
# SPDX-License-Identifier: MIT
set -u
S=D:/rang/tmp/20261202-selfcal-sensitivity
cd C:/Users/gijsm/Worktrees/rang/p10-default
PY=.venv/Scripts/python; A="$PY research/results/selfcal-sensitivity/arms.py"
echo "start $(date -Is)"
G=$(for i in 1 2 3 4 5 6 7 8; do echo G:7.6e-7:$i; done)
L=$(for a in 1e-5 1e-4 1e-3 1e-2; do for i in 1 2 3; do echo G:$a:$i; done; done)
$A $S/off $S/runs off unit W $G "col:$S/on/dev-smoke.ms" $L V:7.6e-7:1 V:7.6e-7:2 V:7.6e-7:3 V:7.6e-7:4
$A $S/off $S/runs off --suffix -again
$A $S/off $S/runs off $G "col:$S/on/dev-smoke.ms" --extra "-multiscale-gain 0.19" --suffix -g19
# the image stage, on its own input: CORRECTED_1GC is the image stage's CORRECTED_DATA, with its flags
echo "end $(date -Is)"
