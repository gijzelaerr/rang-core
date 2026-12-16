#!/usr/bin/env bash
# #383 on ESO 137-006: rang-core stability 8 on arm B's final clean (M0 of
# research/results/dev-img-eso/fullsize.sh: -auto-mask 4.0), MS hard-linked
# from dev-img-eso-src (no copy, no quota) and only read.
set -u
source ~/.rang-env.sh
R=/home/gijs/rang-data/outputs/20261216-stability-383
L="python3 /home/gijs/Github/rang/tools/heavy_lock.py"
cd $R
while [ ! -f logs/build.done ]; do sleep 60; done
grep -q "^exit 0" logs/build.done || exit 1
[ -d eso137-lband-B.ms ] || cp -al /home/gijs/rang-data/outputs/dev-img-eso-src/eso137-lband-B.ms eso137-lband-B.ms
find eso137-lband-B.ms -type f -newer build.sh > logs/eso-ms-newer-before.txt
quota -s > logs/eso-quota-start.txt 2>&1
nice -n 19 ionice -c3 find eso137-lband-B.ms -type f -exec cat {} + > /dev/null
date -Is > logs/eso.start
s=$(date +%s)
$L run --slots 8 --mem 48 -- nice -n 19 ionice -c3 /usr/bin/time -v -o logs/eso.time \
  $R/venv/bin/rang-core stability 8 --out $R/eso -- \
  -size 4800 4800 -scale 1.5asec -weight briggs -0.5 -niter 3000000 -mgain 0.8 -nmiter 25 \
  -auto-threshold 1.0 -wgridder-accuracy 0.0001 -channels-out 6 -join-channels \
  -fit-spectral-pol 3 -auto-mask 4.0 -multiscale -data-column CORRECTED_DATA -field 1 -scans 9,10,11 \
  -unit-weights -no-update-model-required -memory-limit 31 \
  $R/eso137-lband-B.ms > logs/eso.log 2>&1
echo "exit $? wall $(( $(date +%s)-s )) $(date -Is)" > logs/eso.done
find eso137-lband-B.ms -type f -newer build.sh > logs/eso-ms-newer-after.txt
quota -s > logs/eso-quota-end.txt 2>&1
