#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# df_blocks after the first pass's comparison crashed (a non-float column):
# compare the three planned tables with each other and with arms a and c,
# then the cross pass (each limit with the other's read block).
set -uo pipefail
R=$HOME/rang-data/outputs/20261210-df-determinism
cd "$R"
L=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 10 --mem 16 -- nice -n 19 ionice -c3)
P="$R/venv/bin/python $R/df_blocks.py recipes/Df-0.json"
$P blocks-cmp p8=0:@blocks/p8/Df p4=0:@blocks/p4/Df p2.4=0:@blocks/p2.4/Df \
  --against a=bench/a/run/calibrate/Df c=bench/c/run/calibrate/Df > blocks-cmp.out 2>&1
echo "$(date -Is) df_blocks compare rc $?" | tee -a times.txt
s=$(date +%s)
"${L[@]}" env RAYON_NUM_THREADS=8 $P blocks2 x8=8:1130 x2.4=2.4:4953 \
  --against p8=blocks/p8/Df p2.4=blocks/p2.4/Df > blocks2.out 2>&1
echo "$(date -Is) df_blocks cross rc $? wall $(( $(date +%s) - s )) s" | tee -a times.txt
date -Is > drive4.DONE
