#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# After drive.sh: arm k (defaults, --keep, rang-core through dumpwrap.py so
# the polarisation solves' recipes are written), then df_blocks.py on Df's
# recipe and the kept MS under the heavy lock.
set -uo pipefail
R=$HOME/rang-data/outputs/20261210-df-determinism
cd "$R"
while [ ! -e drive.DONE ]; do sleep 60; done
mkdir -p rc
ln -sf "$R/venv/bin/python" rc/python
printf '#!/bin/sh\nDUMP_DIR=%s/recipes exec %s/venv/bin/python %s/dumpwrap.py "$@"\n' "$R" "$R" "$R" > rc/rang-core
chmod +x rc/rang-core
L=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 10 --mem 16 -- nice -n 19 ionice -c3)
s=$(date +%s)
"${L[@]}" "$R/venv/bin/python" "$R/src/tools/dev_bench.py" dev-cal --rang-core "$R/rc/rang-core" \
  --threads 8 --out "$R/bench/k" --keep --expect "$R/bench/a/bench.json" > bench/k.out 2>&1
echo "$(date -Is) arm k threads 8 keep dumpwrap rc $? wall $(( $(date +%s) - s )) s" | tee -a times.txt
chmod -R u+w bench/k/dev-cal.ms
sed -i "s#\"ms\": \".*\"#\"ms\": \"$R/bench/k/dev-cal.ms\"#" recipes/Df-0.json
s=$(date +%s)
"${L[@]}" env RAYON_NUM_THREADS=8 "$R/venv/bin/python" "$R/df_blocks.py" recipes/Df-0.json blocks   p8=8:plan p4=4:plan p2.4=2.4:plan   --against a=bench/a/run/calibrate/Df c=bench/c/run/calibrate/Df > blocks.out 2>&1
echo "$(date -Is) df_blocks plan rc $? wall $(( $(date +%s) - s )) s" | tee -a times.txt
b8=$(python3 -c "import json; print(json.load(open('blocks/report.json'))['variants']['p8']['block'])")
b24=$(python3 -c "import json; print(json.load(open('blocks/report.json'))['variants']['p2.4']['block'])")
s=$(date +%s)
"${L[@]}" env RAYON_NUM_THREADS=8 "$R/venv/bin/python" "$R/df_blocks.py" recipes/Df-0.json blocks2   x8=8:$b24 x2.4=2.4:$b8   --against p8=blocks/p8/Df p2.4=blocks/p2.4/Df > blocks2.out 2>&1
echo "$(date -Is) df_blocks cross rc $? wall $(( $(date +%s) - s )) s" | tee -a times.txt
date -Is > drive2.DONE
