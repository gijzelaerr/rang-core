#!/bin/bash
R=~/rang-data/outputs/20261210-writer-spans
cd ~/Worktrees/rang/writer-spans-check
start=$(date +%s)
python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 8 --mem 16 -- nice -n 19 ionice -c3 python3 tools/check_all.py --quick --no-lock > $R/check-quick.log 2>&1
echo "rc $? wall $(( $(date +%s) - start ))" > $R/check-quick.DONE
