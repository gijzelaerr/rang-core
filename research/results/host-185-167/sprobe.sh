#!/bin/bash
# SPDX-License-Identifier: MIT
# a1probe2.py on nash on the S-band baselines that differ (research/host-185-167.md section 2):
#   bash sprobe.sh S0|S1 SCAN:A1-A2 ...
set -u
blk=$1; shift
case $blk in S0) cb=1747682474 ;; S1) cb=1680455600 ;; *) exit 2 ;; esac
source "$HOME/.rang-env.sh"
R=$HOME/rang-data/outputs/20261216-host185-sband
IN=$HOME/rang-data/outputs/sband-gate-20261127/$cb/dev
python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 2 --mem 8 -- \
  nice -n 19 ionice -c3 /usr/bin/time -v -o "$R/out/probe-$blk.time" \
  apptainer exec --containall -B "$R:/r" -B "$IN:/in:ro" \
    --env PYTHONPATH=/r/rangpkg:/r,NUMBA_CACHE_DIR=/tmp/numba,RAYON_NUM_THREADS=2,OMP_NUM_THREADS=1,OPENBLAS_NUM_THREADS=1 \
    "$HOME/rang-data/oracle-images/rang-tricolour_0.2.1-e1.sif" \
    python /r/a1probe2.py "/in/$cb-dev.ms" /r/strategy.yaml "/r/out/probe-$blk.json" "$@" \
    > "$R/out/probe-$blk.log" 2>&1 < /dev/null
echo "rc=$? $(date -Is)" >> "$R/out/probe-$blk.log"
