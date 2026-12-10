#!/bin/bash
# round2.sh: main and branch arms from ONE worktree and venv (editable
# install, Python-only change), interleaved, two rounds.
R=~/rang-data/outputs/20261209-apply-one-pass
W=~/Worktrees/rang/apply-one-pass
MAIN=fb8aa11e
BR=$(git -C ~/Github/rang rev-parse bundle/apply-one-pass)
arm() { git -C $W checkout -q --detach $1 && $R/arm.sh $W "${@:2}"; }
for i in 1 2; do
  arm $MAIN dev-smoke smoke-m$i ""
  arm $BR dev-smoke smoke-b$i $R/smoke-m$i/bench.json
  arm $MAIN dev-cal cal-m$i "" calibrate apply
  arm $BR dev-cal cal-b$i $R/cal-m$i/bench.json calibrate apply
done
git -C $W checkout -q --detach $BR
cd $W && APPLY_PASS_LOG=$R/smoke-b-p4.passes.jsonl $W/.venv/bin/python tools/dev_bench.py dev-smoke --rang-core $W/.venv/bin/rang-core-prof --threads 8 --out $R/smoke-b-p4 --set data.processes=4 > $R/smoke-b-p4.notes 2>&1
echo ROUND2_DONE
