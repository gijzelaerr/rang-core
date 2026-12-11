#!/bin/bash
# lane.sh <fixture>: after both venvs, under the heavy lock (8 slots, 24 GB, nice 19 /
# ionice -c3) in turn: prep (main), probe.py arms main then branch, plain apply arms
# interleaved m b m b m b, then the dev_bench identity pair (main, branch --expect).
set -u
R=~/rang-data/outputs/20261210-apply-calwt-fast; FX=$1
M=$HOME/Worktrees/rang/apply-calwt-fast-main; B=$HOME/Worktrees/rang/apply-calwt-fast
L="python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 8 --mem 24 -- nice -n 19 ionice -c3"
while [ ! -e $R/venv-apply-calwt-fast-main.DONE ] || [ ! -e $R/venv-apply-calwt-fast.DONE ]; do sleep 30; done
$L bash $R/prep.sh $M $FX
echo PREP_DONE > $R/lane-$FX.prep.DONE
$L bash $R/probe.sh $M $FX $FX-m0 probe
$L bash $R/probe.sh $B $FX $FX-b0 probe
echo PROBE_DONE > $R/lane-$FX.probe.DONE
for i in 1 2 3; do
  $L bash $R/probe.sh $M $FX $FX-m$i plain
  $L bash $R/probe.sh $B $FX $FX-b$i plain
done
echo TIMING_DONE > $R/lane-$FX.timing.DONE
if [ $FX = dev-cal ]; then ST=(calibrate apply); else ST=(); fi
$L bash $R/arm.sh $M $FX id-$FX-m "" "${ST[@]}"
$L bash $R/arm.sh $B $FX id-$FX-b $R/id-$FX-m/bench.json "${ST[@]}"
echo LANE_DONE > $R/lane-$FX.DONE
