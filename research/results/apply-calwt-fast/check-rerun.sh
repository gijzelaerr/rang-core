#!/bin/bash
# check-rerun.sh: check.sh after origin/main moved to b9daa170: the worktree
# apply-calwt-fast-check checked out at the merged branch (tree 749f20fb, sent by
# git bundle), the same 3.14 venv with maturin 1.16.0; quick check under the lock.
set -u
R=~/rang-data/outputs/20261210-apply-calwt-fast; C=$HOME/Worktrees/rang/apply-calwt-fast-check
git -C ~/Github/rang fetch -q origin
cd $C
echo "tree $(git rev-parse HEAD^{tree}) head $(git rev-parse --short HEAD)" > $R/check-quick2.log
[ -x .venv/bin/python ] || ~/.local/bin/uv venv -q -p 3.14 .venv
s=$(date +%s)
python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 8 --mem 16 -- nice -n 19 ionice -c3 \
  .venv/bin/python tools/check_all.py --quick >> $R/check-quick2.log 2>&1
echo "rc $? wall $(( $(date +%s) - s )) s" >> $R/check-quick2.log
echo DONE > $R/check-quick2.DONE
