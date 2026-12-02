#!/bin/bash
# SPDX-License-Identifier: MIT
# drive.sh: P9 arms on dev-smoke (1 round) and dev-smoke-2r, exclusive on glacier, 16 threads.
# M = origin/main python/rang (oracle-src), C = branch write_model true, B = branch default.
set -u
B=/d/rang/tmp/20261201-p9
WT=/c/Users/gijsm/Worktrees/rang/p9-selfcal-io
PY=$WT/.venv/Scripts/python.exe
BRANCH=$WT/.venv/Scripts/rang-core.exe
MAIN=$B/oracle-src/rang-core.bat
cd /c/Users/gijsm/Github/rang
arm() {  # name fixture rang-core keep extra...
  local name=$1 fx=$2 rc=$3 keep=$4; shift 4
  echo "$(date -Is) START $name" >> $B/steps.log
  python tools/heavy_lock.py run -- $PY $WT/tools/dev_bench.py $fx --fixtures $B/fixtures \
    --d-cfg $B/Dcfg --rang-core $rc --threads 16 --out $B/$name $keep "$@" > $B/$name.out 2>&1
  echo "$(date -Is) END $name rc=$?" >> $B/steps.log
}
for fx in dev-smoke dev-smoke-2r; do
  arm M-$fx-1 $fx $MAIN --keep
  arm C-$fx-1 $fx $BRANCH --keep --set selfcal.write_model=true --expect $B/M-$fx-1/bench.json
  arm B-$fx-1 $fx $BRANCH --keep --expect $B/C-$fx-1/bench.json
done
for fx in dev-smoke dev-smoke-2r; do
  arm B-$fx-2 $fx $BRANCH "" --expect $B/M-$fx-1/bench.json
  arm M-$fx-2 $fx $MAIN "" --expect $B/M-$fx-1/bench.json
done
echo "$(date -Is) ALL DONE" >> $B/steps.log
