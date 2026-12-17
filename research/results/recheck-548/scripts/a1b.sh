#!/bin/bash
# SPDX-License-Identifier: MIT
# recheck-548: regenerate A1 m32 (e1-chain.md) in a uv venv (numpy, pyyaml, astropy; the
# oracle image has no astropy), then sband185.py on its 23 scans in the oracle image
# (as research/results/host-185-167/a1_linux.sh, apptainer on nash instead of docker on glacier).
set -u
source "$HOME/.rang-env.sh"
R=$HOME/rang-data/outputs/20261217-recheck-548
IMG=$HOME/rang-data/oracle-images/rang-tricolour_0.2.1-e1.sif
L="python3 $HOME/Github/rang/tools/heavy_lock.py run"
E="--env PYTHONPATH=/r/rangpkg,NUMBA_CACHE_DIR=/tmp/numba,RAYON_NUM_THREADS=8,OMP_NUM_THREADS=1,OPENBLAS_NUM_THREADS=1"
if [ ! -d "$R/a1/data/a1-full-m32.ms" ]; then
  s=$(date +%s)
  $L --slots 4 --mem 16 -- nice -n 19 ionice -c3 env PYTHONPATH="$R/rangpkg" \
    "$R/venv/bin/python" "$R/a1_simtruth.py" generate full "$R/a1/data" --max-per-scan 32 --name a1-full-m32 \
    > "$R/a1/generate.log" 2>&1 < /dev/null
  echo "generate rc=$? $(( $(date +%s) - s )) s" >> "$R/a1/generate.log"
fi
s0=$(date +%s)
for s in $(seq 1 23); do
  $L --slots 8 --mem 32 -- nice -n 19 ionice -c3 apptainer exec --containall -B "$R:/r" $E "$IMG" \
    python /r/sband185.py /r/a1/data/a1-full-m32.ms $s /r/strategy.yaml /r/a1/scan$s.json --block 2016 --threads 8 \
    > "$R/a1/scan$s.log" 2>&1 < /dev/null
  echo "scan $s rc=$? $(tail -1 $R/a1/scan$s.log)" >> "$R/a1/a1.log"
done
echo "a1-done $(( $(date +%s) - s0 )) s $(date -Is)" >> "$R/a1/a1.log"
