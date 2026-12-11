#!/bin/bash
# lane2.sh: 3 interleaved save-bench rounds per fixture; 3 interleaved apply
# probes per fixture; then the dev_bench identity arms beside the quick check
# (check.sh). Each job under the heavy lock, nice 19, ionice -c3.
set -u
R=~/rang-data/outputs/20261210-flagversion-save
B=~/Worktrees/rang/flagversion-save-base; W=~/Worktrees/rang/flagversion-save
L="python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 8 --mem 16 -- nice -n 19 ionice -c3"
st() { echo "$(date -u +%FT%TZ) $*" >> $R/lane.log; }
st savebench; for i in 1 2 3; do for FX in dev-smoke dev-cal; do
  $L bash $R/sb.sh $B $FX m-$FX-$i 3
  $L bash $R/sb.sh $W $FX b-$FX-$i 3
done; done
st probes; for i in 1 2 3; do for FX in dev-smoke dev-cal; do
  $L bash $R/probe.sh $B $FX m-$FX-$i
  $L bash $R/probe.sh $W $FX b-$FX-$i
done; done
bash $R/check.sh > $R/check.out 2>&1 &
st arms-start; mkdir -p $R/runs
$L bash $R/arm.sh $B dev-smoke dev-smoke-m1
$L bash $R/arm.sh $W dev-smoke dev-smoke-b1 $R/runs/dev-smoke-m1/bench.json
$L bash $R/arm.sh $B dev-cal dev-cal-m1
$L bash $R/arm.sh $W dev-cal dev-cal-b1 $R/runs/dev-cal-m1/bench.json
wait
st lane2-done; echo DONE > $R/lane2.DONE
