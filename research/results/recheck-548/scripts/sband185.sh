#!/bin/bash
# SPDX-License-Identifier: MIT
# recheck-548: sband185.py on nash for one S-band scan, wheel from origin/main fb9ec60e
# (after #548). Same as research/results/host-185-167/sband185.sh but its own run root.
#   bash sband185.sh S0|S1 SCAN BLOCK SLOTS MEM_GB
set -u
blk=$1 scan=$2 block=$3 slots=$4 mem=$5
case $blk in S0) cb=1747682474 ;; S1) cb=1680455600 ;; *) exit 2 ;; esac
source "$HOME/.rang-env.sh"
R=$HOME/rang-data/outputs/20261217-recheck-548
IN=$HOME/rang-data/outputs/sband-gate-20261127/$cb/dev
tag=$blk-scan$scan
python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots "$slots" --mem "$mem" -- \
  nice -n 19 ionice -c3 /usr/bin/time -v -o "$R/out/$tag.time" \
  apptainer exec --containall -B "$R:/r" -B "$IN:/in:ro" \
    --env PYTHONPATH=/r/rangpkg,NUMBA_CACHE_DIR=/tmp/numba,RAYON_NUM_THREADS=$slots,OMP_NUM_THREADS=1,OPENBLAS_NUM_THREADS=1 \
    "$HOME/rang-data/oracle-images/rang-tricolour_0.2.1-e1.sif" \
    python /r/sband185.py "/in/$cb-dev.ms" "$scan" /r/strategy.yaml "/r/out/$tag.json" \
      --block "$block" --threads "$slots" > "$R/out/$tag.log" 2>&1 < /dev/null
echo "rc=$? $(date -Is)" >> "$R/out/$tag.log"
