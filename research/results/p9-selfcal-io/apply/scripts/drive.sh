#!/bin/bash
# SPDX-License-Identifier: MIT
# drive.sh: P9 apply-half arms on dev-smoke and dev-smoke-2r, exclusive on glacier, 16 threads.
# M = origin/main c2784a7e (oracle-src: its python/rang and _core.pyd), O = branch default,
# A = branch, selfcal.apply_in_imager=true.
set -u
B=/d/rang/tmp/20261201-p9apply
SRC=/d/rang/tmp/20261130-run-speed
WT=/c/Users/gijsm/Worktrees/rang/p9-apply
PY=$WT/.venv/Scripts/python.exe
BRANCH=$WT/.venv/Scripts/rang-core.exe
MAIN=$B/rang-core-main.bat
cd /c/Users/gijsm/Github/rang
arm() {  # name fixture rang-core keep extra...
  local name=$1 fx=$2 rc=$3 keep=$4; shift 4
  echo "$(date -Is) START $name" >> $B/steps.log
  python tools/heavy_lock.py run -- $PY $WT/tools/dev_bench.py $fx --fixtures $SRC/fixtures \
    --d-cfg $SRC/Dcfg --rang-core $rc --threads 16 --out $B/$name $keep "$@" > $B/$name.out 2>&1
  echo "$(date -Is) END $name rc=$?" >> $B/steps.log
}
ON="--set selfcal.apply_in_imager=true"
arm M-dev-smoke-2r-1 dev-smoke-2r $MAIN --keep
arm O-dev-smoke-2r-1 dev-smoke-2r $BRANCH --keep --expect $B/M-dev-smoke-2r-1/bench.json
arm A-dev-smoke-2r-1 dev-smoke-2r $BRANCH --keep $ON --expect $B/O-dev-smoke-2r-1/bench.json
arm M-dev-smoke-1 dev-smoke $MAIN ""
arm A-dev-smoke-1 dev-smoke $BRANCH "" $ON --expect $B/M-dev-smoke-1/bench.json
arm O-dev-smoke-2r-2 dev-smoke-2r $BRANCH "" --expect $B/O-dev-smoke-2r-1/bench.json
arm A-dev-smoke-2r-2 dev-smoke-2r $BRANCH "" $ON --expect $B/A-dev-smoke-2r-1/bench.json
echo "$(date -Is) ALL DONE" >> $B/steps.log
