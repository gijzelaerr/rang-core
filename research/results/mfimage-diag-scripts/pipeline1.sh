#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# mfimage-diag batch 1 (research/v5-obit.md section 12): conversion and check (a) as V5, then
# the Niter-0 arms (MFImage frozen + saveBeam; MFImage with the weighting grid of the full image;
# WSClean niter 0) and V5's WSClean CLEAN again for re-scoring. One lock ticket per step.
#   setsid nohup pipeline1.sh > logs/pipeline1.out 2>&1 < /dev/null &
set -uo pipefail
W=$HOME/Worktrees/rang/mfimage-diag
R=$HOME/rang-data/outputs/20261208-mfimage-diag
D=$W/research/results/mfimage-diag-scripts/diag.py
export RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320
L="python3 $HOME/Github/rang/tools/heavy_lock.py run"
N="nice -n 19 ionice -c3"
step() { echo "## $(date -Is) $*"; }
cd "$R"
until [ -f data/cal.ms.copied ]; do sleep 60; done
step copied; (cd data/cal.ms && sha256sum table.f*) > data/cal.ms-sha256.txt
if [ ! -s uv/P.uvtab ]; then step convert; $L --slots 1 --mem 8 -- $N python3 $D convert || { echo FAILED convert; exit 1; }; fi
if [ ! -s select/check-a-P.json ]; then step check-a; $L --slots 1 --mem 16 -- $N python3 $D check-a || echo FAILED check-a; fi
step arms
$L --slots 16 --mem 24 -- $N python3 $D o O-n0 0 16 saveBeam=Boo:T prtLv=Int:2 &
$L --slots 16 --mem 24 -- $N python3 $D o O-n0-grid 0 16 saveBeam=Boo:T prtLv=Int:2 nuGrid=Int:4095 nvGrid=Int:4095 &
$L --slots 8 --mem 48 -- $N python3 $D w W-n0 8 -niter 0 &
wait
$L --slots 16 --mem 48 -- $N python3 $D w W-c 16 &
wait
step DONE
