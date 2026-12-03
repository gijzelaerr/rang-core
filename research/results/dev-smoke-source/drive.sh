#!/bin/bash
# SPDX-License-Identifier: MIT
# drive.sh: both bases and their arms, in one shared hold
set -u
export RAYON_NUM_THREADS=6 OMP_NUM_THREADS=6
W=C:/Users/gijsm/Worktrees/rang/dev-smoke-source; S=D:/rang/tmp/20261203-dev-smoke-source
PY=$W/.venv/Scripts/python.exe; R=$W/research/results/dev-smoke-source
$PY $R/arms.py $S own A0 A1 && $PY $R/arms.py $S staticall A2 A3 A4
