#!/bin/bash
# SPDX-License-Identifier: MIT
# lane.sh <smoke|cal>: three interleaved rounds main, branch; each arm in its
# own shared heavy-lock hold at nice 19 / ionice -c3 (nash)
R=~/rang-data/outputs/20261210-writer-spans
M=~/Worktrees/rang/writer-spans-main; B=~/Worktrees/rang/writer-spans
L="python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 9"
N="nice -n 19 ionice -c3"
for i in 1 2 3; do
  case $1 in
    smoke) $L --mem 8 -- $N $R/arm.sh $M dev-smoke smoke-m$i ""
           $L --mem 8 -- $N $R/arm.sh $B dev-smoke smoke-b$i $R/smoke-m$i/bench.json ;;
    cal)   $L --mem 10 -- $N $R/arm.sh $M dev-cal cal-m$i "" flag calibrate apply
           $L --mem 10 -- $N $R/arm.sh $B dev-cal cal-b$i $R/cal-m$i/bench.json flag calibrate apply ;;
  esac
done
echo LANE_DONE $1 > $R/lane-$1.DONE
