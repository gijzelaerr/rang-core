#!/bin/bash
R=~/rang-data/outputs/20261210-apply-overlap
M=~/Worktrees/rang/apply-overlap-main; B=~/Worktrees/rang/apply-overlap
for i in 1 2; do
  $R/arm.sh $M dev-smoke smoke-m$i 1 ""
  $R/arm.sh $B dev-smoke smoke-b$i 1 $R/smoke-m$i/bench.json
done
$R/arm.sh $M dev-smoke smoke-p4-m 4 ""
$R/arm.sh $B dev-smoke smoke-p4-b 4 $R/smoke-p4-m/bench.json
echo LANE_SMOKE_DONE
