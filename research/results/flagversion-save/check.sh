#!/bin/bash
set -u
R=~/rang-data/outputs/20261210-flagversion-save
cd ~/Worktrees/rang/flagversion-save-check
export UV_INDEX_URL=https://pypi.org/simple CARGO_BUILD_JOBS=8 RUSTUP_TOOLCHAIN=1.93.1
s=$(date +%s)
python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 8 --mem 16 -- nice -n 19 ionice -c3 python3 tools/check_all.py --quick > $R/check.log 2>&1
echo "rc $? $(( $(date +%s) - s )) s commit $(git rev-parse --short HEAD)" > $R/check.DONE
