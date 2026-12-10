#!/bin/bash
# drive.sh: builds, then the quick check and the two lanes at once (nash)
R=~/rang-data/outputs/20261210-writer-spans
L="python3 $HOME/Github/rang/tools/heavy_lock.py run"
N="nice -n 19 ionice -c3"
$L --slots 8 --mem 8 -- $N bash $R/build.sh ~/Worktrees/rang/writer-spans-main > $R/build-main.log 2>&1 &
$L --slots 8 --mem 8 -- $N bash $R/build.sh ~/Worktrees/rang/writer-spans > $R/build-branch.log 2>&1 &
wait
grep -q BUILD_DONE $R/build-main.log && grep -q BUILD_DONE $R/build-branch.log || { echo BUILD_FAILED > $R/drive.DONE; exit 1; }
(cd ~/Worktrees/rang/writer-spans && start=$(date +%s) && $L --slots 8 --mem 16 -- $N .venv/bin/python tools/check_all.py --quick > $R/check-quick.log 2>&1; echo "rc $? wall $(( $(date +%s) - start ))" > $R/check-quick.DONE) &
bash $R/lane.sh smoke > $R/lane-smoke.log 2>&1 &
bash $R/lane.sh cal > $R/lane-cal.log 2>&1 &
wait
echo DRIVE_DONE > $R/drive.DONE
