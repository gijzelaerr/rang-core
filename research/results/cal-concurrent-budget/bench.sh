#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #456: one dev_bench run of FIXTURE with VENV's build (main or branch)
# and RANG_CAL_CONCURRENT_SPLIT=SPLIT ("-" leaves it unset), the process tree
# sampled each second (sample.py: parent and child apart).
# bench.sh FIXTURE VENV SPLIT TAG [dev_bench args...]
set -uo pipefail
R=$HOME/rang-data/outputs/20261210-cal-concurrent-budget
fx=$1; venv=$2; split=$3; tag=$4; shift 4; out=$R/bench/$fx-$tag
[ -e "$out" ] && { echo "$out exists"; exit 1; }
mkdir -p "$R/bench"
env_split=(); [ "$split" != "-" ] && env_split=(RANG_CAL_CONCURRENT_SPLIT="$split")
s=$(date +%s.%N)
env "${env_split[@]}" "$R/venv-$venv/bin/python" "$R/src-$venv/tools/dev_bench.py" "$fx" \
  --rang-core "$R/venv-$venv/bin/rang-core" --threads 8 --out "$out" "$@" \
  > "$out.out" 2>&1 &
pid=$!
python3 "$R/sample.py" "$pid" "$out.samples.tsv" &
sp=$!
wait $pid; rc=$?
wait $sp
e=$(date +%s.%N)
echo "$(date -Is) bench $fx $venv $split $tag rc $rc wall $(python3 -c "print(round($e - $s, 1))")" | tee -a "$R/bench/DONE.log"
exit $rc
