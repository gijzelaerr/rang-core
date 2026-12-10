#!/bin/bash
# lane.sh <fixture> <pairs>: <pairs> interleaved dev_bench pairs (base, branch), then 3
# interleaved apply probes per build; each job under the heavy lock.
set -u
R=~/rang-data/outputs/20261210-apply-setup; FX=$1; NP=$2
B=~/Worktrees/rang/apply-setup-base; W=~/Worktrees/rang/apply-setup
L="python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 8 --mem 16 -- nice -n 19 ionice -c3"
mkdir -p $R/runs
for i in $(seq 1 $NP); do
  $L bash $R/arm.sh $B $FX $FX-m$i
  $L bash $R/arm.sh $W $FX $FX-b$i $R/runs/$FX-m$i/bench.json
done
for i in 1 2 3; do
  $L bash $R/probe.sh $B $FX m-$FX-$i
  $L bash $R/probe.sh $W $FX b-$FX-$i
done
echo DONE > $R/lane-$FX.DONE
