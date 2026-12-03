#!/bin/bash
# SPDX-License-Identifier: MIT
# Byte identity of the switched-off resync with main, and the default against it
# (research/p10-fourier-minor.md section 9): default_arms.sh main|branch
set -u
S=D:/rang/tmp/20261202-selfcal-sensitivity
cd C:/Users/gijsm/Worktrees/rang/p10-default
R=research/results/selfcal-sensitivity; A=".venv/Scripts/python $R/arms.py $S/off"
D=$S/default-$1
I="--argv-json $S/work/img/argv.json --ms $S/work/img/dev-smoke.ms"
T="--argv-json research/results/p10-fourier-minor/default-argv-s3.json --ms D:/rang/data/20261102-gemclean-bench-sims/s3.ms"
K="--argv-json $R/argv3k.json --ms $S/cut3k.ms"
run() { # label, extra
  $A $D/final off "--extra=$2" --suffix=$1
  $A $D/image off "--extra=$2" --suffix=$1 $I
  $A $D/3k off "--extra=$2" --suffix=$1 $K
}
date -Is; sha256sum python/rang/_core.pyd
run -gauss "-multiscale-shape gaussian"
if [ $1 = main ]; then
  run -plain ""
else
  run -plain "-no-multiscale-fourier-resync"
  run -default ""
  run -explicit "-multiscale-fourier-resync"
  $A $D/final off "--extra=-multiscale-shape gaussian -multiscale-fourier-resync" --suffix=-refused
fi
if [ $1 = branch ]; then
  $A $D/s3 off "--extra=-no-multiscale-fourier-resync" --suffix=-plain $T
  $A $D/s3 off --suffix=-default $T
fi
echo "end $(date -Is)"
