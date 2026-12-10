#!/bin/bash
R=~/rang-data/outputs/20261210-apply-overlap
M=~/Worktrees/rang/apply-overlap-main; B=~/Worktrees/rang/apply-overlap
$R/arm.sh $M dev-cal cal-p4-m 4 "" calibrate apply
$R/arm.sh $B dev-cal cal-p4-b 4 $R/cal-p4-m/bench.json calibrate apply
echo LANE_CALP4_DONE
