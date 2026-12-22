#!/bin/bash
# Stokes V dirty image of the target (FIELD 1, ESO137-001) of an arm's final
# MS, for vdiff-reweight-417.md section 4 (Briggs -0.5, the entry's image
# size and cell). Run under the heavy lock:
#   heavy_lock.py run --slots 8 --mem 24 -- nice -n 19 ionice -c3 vimage.sh VENV ARM_FOLDER
set -e
venv=$1
arm=$2
start=$(date +%s)
"$venv/bin/gemclean" -name "$arm/i-dirty" -size 4800 4800 -scale 1.5asec \
  -weight briggs -0.5 -pol I -field 1 -niter 0 -data-column CORRECTED_DATA \
  -no-update-model-required -j 8 "$arm/eso137-lband-B.ms"
echo "iimage $arm seconds $(( $(date +%s) - start ))"
