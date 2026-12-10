#!/bin/bash
# lane1.sh: the branch venv, the straces (quiet, and beside a 16 GB dd), then the
# preps (base build). Each job under the heavy lock, nice 19, ionice -c3.
set -u
R=~/rang-data/outputs/20261210-flagversion-save
B=~/Worktrees/rang/flagversion-save-base; W=~/Worktrees/rang/flagversion-save
L="python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 8 --mem 16 -- nice -n 19 ionice -c3"
st() { echo "$(date -u +%FT%TZ) $*" >> $R/lane.log; }
st venv; $L bash $R/venv.sh $W > $R/venv-branch.log 2>&1
st strace; for FX in dev-smoke dev-cal; do
  $L bash $R/st.sh $B $FX m-$FX-quiet
  $L bash $R/st.sh $W $FX b-$FX-quiet
done
$L bash $R/st.sh $B dev-cal m-dev-cal-load load
$L bash $R/st.sh $W dev-cal b-dev-cal-load load
st prep; $L bash $R/prep.sh $B dev-smoke; $L bash $R/prep.sh $B dev-cal
st lane1-done; echo DONE > $R/lane1.DONE
