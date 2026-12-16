#!/usr/bin/env bash
# #383 on dev-smoke: rang-core stability 8 on the selfcal final clean, argv of
# bench/run/selfcal/summary.json fields[0].final_image (less -name), on the bench's kept MS.
set -u
source ~/.rang-env.sh
R=/home/gijs/rang-data/outputs/20261216-stability-383
cd $R
date -Is > logs/smoke.start
s=$(date +%s)
python3 /home/gijs/Github/rang/tools/heavy_lock.py run --slots 8 --mem 16 -- nice -n 19 ionice -c3 /usr/bin/time -v -o logs/smoke.time \
  $R/venv/bin/rang-core stability 8 --out $R/smoke -- \
  -size 1536 1536 -scale 6asec -weight briggs 0.5 -niter 1000000 -mgain 0.9 -auto-threshold 3.0 \
  -wgridder-accuracy 0.0001 -channels-out 2 -join-channels -fit-spectral-pol 2 -auto-mask 5.0 -multiscale \
  -data-column CORRECTED_DATA -field 3 -unit-weights -no-update-model-required -memory-limit 8 \
  $R/bench/dev-smoke.ms > logs/smoke.log 2>&1
echo "exit $? wall $(( $(date +%s)-s )) $(date -Is)" > logs/smoke.done
F=bench/run/selfcal/ILTJ153010/final
sha256sum $F/image-MFS-model.fits $F/image-MFS-image.fits smoke/run-0-MFS-model.fits smoke/run-0-MFS-image.fits > logs/smoke-control.sha256
