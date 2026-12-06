#!/bin/bash
# SPDX-License-Identifier: MIT
# research/dev-smoke-source.md section 11, with selfcal-sensitivity's scripts unchanged; one shared 6-slot hold
set -u
W=C:/Users/gijsm/Worktrees/rang/dev-smoke-nmiter; S=D:/rang/tmp/20261203-dev-smoke-nmiter
PY=$W/.venv/Scripts/python.exe; A=$W/research/results/selfcal-sensitivity
cd $W
$PY tools/dev_bench.py dev-smoke-sky --fixtures $S/fixtures --d-cfg $S/Dcfg --rang-core $W/.venv/Scripts/rang-core.exe \
  --threads 6 --out $S/sky --keep --set 'image.extra_args=["-nmiter","2"]' || exit 1
export RAYON_NUM_THREADS=6 OMP_NUM_THREADS=6
G=$(for i in 11 12 13 14 15 16 17 18; do echo G:7.6e-7:$i; done)
$PY $A/image_stage.py $S/sky $S/istage
I="--argv-json $S/istage/argv.json --ms $S/istage/dev-smoke-sky.ms"
$PY $A/arms.py $S/sky $S/final off unit $G --threads 6
$PY $A/arms.py $S/sky $S/final off --suffix=-again --threads 6
$PY $A/arms.py $S/sky $S/image off unit $G --threads 6 $I
$PY $A/arms.py $S/sky $S/image off --suffix=-again --threads 6 $I
for k in final image; do
  $PY $A/score.py $S/$k/off $S/score-$k.json $S/$k/off-again $S/$k/unit $S/$k/G_*
done
# the diagnosis: section 10's full-depth image stage again
$PY -c "
import json
a = json.load(open('$S/istage/argv.json'))
i = a.index('-nmiter')
del a[i : i + 2]
json.dump(a, open('$S/istage/argv-full.json', 'w'))"
$PY $A/arms.py $S/sky $S/deep off G:7.6e-7:1 G:7.6e-7:3 G:7.6e-7:4 --threads 6 --argv-json $S/istage/argv-full.json --ms $S/istage/dev-smoke-sky.ms
echo "end $(date -Is)"
