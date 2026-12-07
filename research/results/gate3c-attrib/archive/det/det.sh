#!/bin/bash
set -e
P=/home/gijs/Build/tmp/20261207-gate3c-attrib/venv/bin/python
for t in 2 8; do mkdir -p /home/gijs/rang-data/outputs/20261207-gate3c-attrib/det/t$t; RAYON_NUM_THREADS=$t OMP_NUM_THREADS=$t /usr/bin/time -v -o /home/gijs/rang-data/outputs/20261207-gate3c-attrib/det/t$t.time $P -m rang.gemclean -name /home/gijs/rang-data/outputs/20261207-gate3c-attrib/det/t$t/image -size 1024 1024 -scale 4asec -weight briggs 0.5 -niter 20000 -mgain 0.9 -auto-threshold 3.0 -auto-mask 5.0 -multiscale -channels-out 4 -join-channels -fit-spectral-pol 2 -wgridder-accuracy 0.0001 -data-column DATA -field 0 -no-update-model-required /home/gijs/rang-data/dev-fixtures/dev-smoke/dev-smoke.ms > /home/gijs/rang-data/outputs/20261207-gate3c-attrib/det/t$t.out 2>&1; done
cd /home/gijs/rang-data/outputs/20261207-gate3c-attrib/det; for f in t2/*.fits; do b=$(basename $f); cmp -s t2/$b t8/$b && echo "same $b" || echo "DIFF $b"; done > cmp.txt
