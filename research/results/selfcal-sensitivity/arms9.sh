#!/bin/bash
# SPDX-License-Identifier: MIT
# The pipeline with the new configuration key (p10-fourier-minor.md 9.2), then the cut to its own stop (selfcal-sensitivity.md 8)
set -u
S=D:/rang/tmp/20261202-selfcal-sensitivity
W=C:/Users/gijsm/Worktrees/rang/p10-default
cd $W
R=research/results/selfcal-sensitivity
c="--fixtures $S/fixtures --d-cfg $S/Dcfg --rang-core $W/.venv/Scripts/rang-core.exe --threads 16"
echo "start $(date -Is)"
.venv/Scripts/python tools/dev_bench.py dev-smoke $c --out $S/pipe-off --set image.multiscale_fourier_resync=false --expect $S/off/bench.json; echo "off $?"
.venv/Scripts/python tools/dev_bench.py dev-smoke $c --out $S/pipe-default --expect $S/on/bench.json; echo "default $?"
A=".venv/Scripts/python $R/arms.py $S/off $S/runs-3kfull --argv-json $R/argv3k-full.json --ms $S/cut3k.ms"
$A off --suffix=-default
$A off G:7.6e-7:1 G:7.6e-7:2 G:7.6e-7:3 G:7.6e-7:4 --extra=-no-multiscale-fourier-resync
echo "end $(date -Is)"
