#!/bin/bash
set -u
R=~/rang-data/outputs/20261210-apply-setup
python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 8 --mem 16 -- nice -n 19 ionice -c3 bash $R/venv.sh $HOME/Worktrees/rang/apply-setup > $R/venv-branch.log 2>&1
echo DONE > $R/lane-venv-branch.DONE
