#!/bin/bash
set -uo pipefail
R=$HOME/rang-data/outputs/20261210-skip-filled-b-2
cd "$R"
S=$R/nash.sh
{ bash $S src main main && bash $S src branch skip-filled-b; } > src.log 2>&1 || { echo FAIL > SRC.FAIL; exit 1; }
bash $S build main > build-main.log 2>&1 & p1=$!
bash $S build branch > build-branch.log 2>&1 & p2=$!
wait $p1 || { echo FAIL > BUILD.FAIL; }
wait $p2 || { echo FAIL > BUILD.FAIL; }
[ -e BUILD.FAIL ] && exit 1
touch BUILD.DONE
bash $S bench main-1 off-1 > bench-a.log 2>&1 &
sleep 60
bash $S bench on-c-1 on-s-1 > bench-b.log 2>&1 &
wait
touch BENCH.DONE
