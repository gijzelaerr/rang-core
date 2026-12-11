#!/bin/bash
# lane3.sh: 3 interleaved apply probes per fixture with probe2.sh (no sync
# before the apply), to place the dev_bench arms' apply wall (equal CPU,
# 15-17 s more wall on the branch). Each job under the heavy lock, nice 19,
# ionice -c3.
set -u
R=~/rang-data/outputs/20261210-flagversion-save
B=~/Worktrees/rang/flagversion-save-base; W=~/Worktrees/rang/flagversion-save
L="python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 8 --mem 16 -- nice -n 19 ionice -c3"
st() { echo "$(date -u +%FT%TZ) $*" >> $R/lane.log; }
st probes2; for i in 1 2 3; do for FX in dev-smoke dev-cal; do
  $L bash $R/probe2.sh $B $FX m-$FX-$i
  $L bash $R/probe2.sh $W $FX b-$FX-$i
done; done
python3 $W/research/results/flagversion-save/phases.py $R/probe2 > $R/phases2.log 2>&1
st lane3-done; echo DONE > $R/lane3.DONE
