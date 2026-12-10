#!/bin/bash
# lane-setup.sh: base worktree venv, then the two preps, each under the heavy lock
set -u
R=~/rang-data/outputs/20261210-apply-setup; B=~/Worktrees/rang/apply-setup-base
L="python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 8 --mem 16 -- nice -n 19 ionice -c3"
$L bash $R/venv.sh $B > $R/venv-base.log 2>&1
$L bash $R/prep.sh $B dev-smoke
$L bash $R/prep.sh $B dev-cal
echo DONE > $R/lane-setup.DONE
