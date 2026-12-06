#!/bin/bash
# SPDX-License-Identifier: MIT
# research/dev-smoke-source.md section 9: dev-smoke against bench-off.json, dev-smoke-sky, and the G arms
# (selfcal-sensitivity's scripts, unchanged). One shared 6-slot hold.
set -u
W=C:/Users/gijsm/Worktrees/rang/dev-smoke-sky; S=D:/rang/tmp/20261203-dev-smoke-sky
PY=$W/.venv/Scripts/python.exe; A=$W/research/results/selfcal-sensitivity
cd $W
C="--fixtures $S/fixtures --d-cfg $S/Dcfg --rang-core $W/.venv/Scripts/rang-core.exe --threads 6"
$PY tools/dev_bench.py dev-smoke $C --out $S/smoke --expect $A/bench-off.json; echo "smoke rc $? $(date -Is)"
$PY tools/dev_bench.py dev-smoke-sky $C --out $S/sky --keep || exit 1; echo "sky $(date -Is)"
G=$(for i in 1 2 3 4 5 6 7 8; do echo G:7.6e-7:$i; done)
export RAYON_NUM_THREADS=6 OMP_NUM_THREADS=6
$PY $A/arms.py $S/sky $S/final off unit $G --threads 6
$PY $A/arms.py $S/sky $S/final off --suffix -again --threads 6
$PY $A/image_stage.py $S/sky $S/istage && \
$PY $A/arms.py $S/sky $S/image off unit $G --threads 6 --argv-json $S/istage/argv.json --ms $S/istage/dev-smoke-sky.ms
$PY $A/arms.py $S/sky $S/image off --suffix -again --threads 6 --argv-json $S/istage/argv.json --ms $S/istage/dev-smoke-sky.ms
for k in final image; do
  $PY $A/score.py $S/$k/off $S/score-$k.json $S/$k/off-again $S/$k/unit $S/$k/G_*
done
echo "end $(date -Is)"
