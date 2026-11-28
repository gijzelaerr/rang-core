#!/bin/sh
# SPDX-License-Identifier: MIT
# P3 GeMClean arms of research/gate3c-averaging.md on glacier (8 threads):
# the noise twin's dirty image, G (E2-N's settings) and G-deep. Usage: p3_run.sh OUTROOT PYTHON
O=$1/p3; PY=$2
export RAYON_NUM_THREADS=8
G="-size 3072 3072 -scale 2asec -weight briggs 0.5 -wgridder-accuracy 0.0001 -channels-out 8 -join-channels -data-column DATA -unit-weights -no-update-model-required"
C="-niter 1000000 -mgain 0.9 -multiscale -fit-spectral-pol 2"
s=$(date +%s); $PY -m rang.gemclean -name $O/twin/twin -niter 0 $G $O/p3noise.ms > $O/twin.out 2>&1; echo "twin rc $? $(( $(date +%s)-s )) s"
s=$(date +%s); $PY -m rang.gemclean -name $O/G/G $C -auto-threshold 3.0 -auto-mask 5.0 $G $O/p3.ms > $O/G.out 2>&1; echo "G rc $? $(( $(date +%s)-s )) s"
s=$(date +%s); $PY -m rang.gemclean -name $O/Gdeep/G $C -auto-threshold 1.0 -auto-mask 3.0 $G $O/p3.ms > $O/Gdeep.out 2>&1; echo "Gdeep rc $? $(( $(date +%s)-s )) s"
