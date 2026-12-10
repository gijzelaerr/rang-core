#!/bin/bash
# lane0.sh: after lane1 (and the check of 67e2cae6), the branch worktree moved to
# origin/flagversion-save and its venv rebuilt; the straces again for the branch;
# then lane2's save bench and apply probes; then the quick check of the branch
# head beside lane2's dev_bench arms.
set -u
R=~/rang-data/outputs/20261210-flagversion-save
B=~/Worktrees/rang/flagversion-save-base; W=~/Worktrees/rang/flagversion-save
L="python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 8 --mem 16 -- nice -n 19 ionice -c3"
st() { echo "$(date -u +%FT%TZ) $*" >> $R/lane.log; }
until [ -f $R/lane1.DONE ] && [ -f $R/check.DONE ]; do sleep 60; done
mv $R/check.DONE $R/check-67e2cae6.DONE; mv $R/check.log $R/check-67e2cae6.log
git -C ~/Github/rang fetch -q origin
git -C $W checkout -q --detach origin/flagversion-save
git -C ~/Worktrees/rang/flagversion-save-check checkout -q --detach origin/flagversion-save
st "venv2 $(git -C $W rev-parse --short HEAD)"; $L bash $R/venv.sh $W > $R/venv-branch2.log 2>&1
st strace2; for FX in dev-smoke dev-cal; do $L bash $R/st.sh $W $FX b2-$FX-quiet; done
$L bash $R/st.sh $W dev-cal b2-dev-cal-load load
sed -i 's/^st arms;/bash $R\/check.sh \&\nst arms;/' $R/lane2.sh
bash $R/lane2.sh
st lane0-done; echo DONE > $R/lane0.DONE
