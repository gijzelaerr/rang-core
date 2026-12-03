#!/bin/bash
# SPDX-License-Identifier: MIT
# drive.sh's second `off` runs (`--suffix -again` failed on argument parsing there) and the scores
set -u
W=C:/Users/gijsm/Worktrees/rang/dev-smoke-sky; S=D:/rang/tmp/20261203-dev-smoke-sky
PY=$W/.venv/Scripts/python.exe; A=$W/research/results/selfcal-sensitivity
export RAYON_NUM_THREADS=6 OMP_NUM_THREADS=6
$PY $A/arms.py $S/sky $S/final off --suffix=-again --threads 6
$PY $A/arms.py $S/sky $S/image off --suffix=-again --threads 6 --argv-json $S/istage/argv.json --ms $S/istage/dev-smoke-sky.ms
for k in final image; do
  $PY $A/score.py $S/$k/off $S/score-$k.json $S/$k/off-again $S/$k/unit $S/$k/G_*
done
echo "end $(date -Is)"
