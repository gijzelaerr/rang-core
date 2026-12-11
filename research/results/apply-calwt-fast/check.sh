#!/bin/bash
# check.sh: tools/check_all.py --quick on the branch merged with origin/main, in
# its own nash worktree with a Python 3.14 venv (the arms' worktree venv is 3.12,
# which the docs extra's sphinx 9.2 refuses), under the heavy lock, nice 19 / ionice -c3.
set -u
R=~/rang-data/outputs/20261210-apply-calwt-fast; C=$HOME/Worktrees/rang/apply-calwt-fast-check
git -C ~/Github/rang fetch -q origin
[ -d $C ] || git -C ~/Github/rang worktree add --detach $C 5e705a7d
cd $C
git -c user.name="Gijs Molenaar" -c user.email=gijsmolenaar@gmail.com merge -q --no-edit origin/main
echo "tree $(git rev-parse HEAD^{tree}) head $(git rev-parse --short HEAD)" > $R/check-quick2.log
[ -x .venv/bin/python ] || ~/.local/bin/uv venv -q -p 3.14 .venv
s=$(date +%s)
python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 8 --mem 16 -- nice -n 19 ionice -c3 \
  .venv/bin/python tools/check_all.py --quick >> $R/check-quick2.log 2>&1
echo "rc $? wall $(( $(date +%s) - s )) s" >> $R/check-quick2.log
echo DONE > $R/check-quick2.DONE
