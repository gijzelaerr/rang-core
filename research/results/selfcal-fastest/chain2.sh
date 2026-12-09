#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# selfcal-fastest after merging main b51bec72: rebuild both venvs, then dev-cal and sd16c main vs branch, in parallel.
set -uo pipefail
B=$HOME/Build/tmp/20261207-selfcal-fastest
R=$HOME/rang-data/outputs/20261207-selfcal-fastest/smoke2
WT=$HOME/Worktrees/rang/selfcal-fastest
mkdir -p $R
lock() { local s=$1 m=$2; shift 2; env -u RANG_HEAVY_LOCK_HELD RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 python3 $HOME/Github/rang/tools/heavy_lock.py run --slots $s --mem $m -- nice -n 19 ionice -c3 "$@"; }
build() { rm -rf $2; cd $B && lock 8 16 bash $WT/research/results/sd-parallel/build.sh $1 $2 > $B/build2-$3.log 2>&1; echo "build $3 rc=$?"; }
build $HOME/Worktrees/rang/selfcal-fastest-main $B/venv2-main main &
build $WT $B/venv2-branch branch &
wait
M=$B/venv2-main; N=$B/venv2-branch
SD16="selfcal.terms=[{\"type\": \"Sd\", \"solint\": 16}]"
arm() { local tag=$1 v=$2 fx=$3; shift 3; echo "$(date --iso-8601=seconds) start $tag"; lock 8 24 $v/bin/python $WT/tools/dev_bench.py $fx --rang-core $v/bin/rang-core --threads 8 --out $R/$tag "$@" > $R/$tag.out 2>&1; echo "$(date --iso-8601=seconds) end $tag rc=$?"; }
arm cal-main $M dev-cal &
arm sd16c-main $M dev-smoke-sky --set "$SD16" --set selfcal.average_time=false --set data.chunk_rows=40000 &
wait
arm cal-branch $N dev-cal --expect $R/cal-main/bench.json &
arm sd16c-branch $N dev-smoke-sky --set "$SD16" --set selfcal.average_time=false --set data.chunk_rows=40000 --expect $R/sd16c-main/bench.json &
wait
echo "$(date --iso-8601=seconds) chain2 done"
