#!/bin/bash
# SPDX-License-Identifier: MIT
# drive2.sh: the post hoc arms of section 5
set -u
export RAYON_NUM_THREADS=6 OMP_NUM_THREADS=6
W=C:/Users/gijsm/Worktrees/rang/dev-smoke-source; S=D:/rang/tmp/20261203-dev-smoke-source
PY=$W/.venv/Scripts/python.exe; R=$W/research/results/dev-smoke-source
$PY $R/arms.py $S staticall A5 && $PY $R/arms.py $S own A6
