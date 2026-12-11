#!/bin/bash
# off.sh: the dev-smoke apply alone with apply.calwt false (D's default), main and
# branch interleaved m b m b m b on fresh copies of prep-dev-smoke (probe.sh, plain),
# under the heavy lock; each copy is hashed (hashes.json) and deleted afterwards by
# its exact path.
set -u
R=~/rang-data/outputs/20261210-apply-calwt-fast
M=$HOME/Worktrees/rang/apply-calwt-fast-main; B=$HOME/Worktrees/rang/apply-calwt-fast
L="python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 8 --mem 24 -- nice -n 19 ionice -c3"
mkdir -p $R/prep-off
sed 's/^  calwt: true$/  calwt: false/' $R/prep-dev-smoke/dev-smoke.yaml > $R/prep-off/dev-smoke.yaml
for i in 1 2 3; do
  for a in m b; do
    W=$M; [ $a = b ] && W=$B
    $L env PROBE_CFG=$R/prep-off/dev-smoke.yaml bash $R/probe.sh $W dev-smoke off-$a$i plain
  done
done
echo DONE > $R/off.DONE
