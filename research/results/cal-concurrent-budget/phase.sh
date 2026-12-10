#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #456 evidence. build: wheels and venvs of main and the branch. bench:
# dev_bench identity (branch at both splits --expect main, dev-cal and
# dev-smoke). round TAG ORDER...: one round of timed runs, each its own
# heavy-lock hold (shared, 10 slots, 16 GB). STEP.DONE or STEP.FAILED at the end.
set -uo pipefail
R=$HOME/rang-data/outputs/20261210-cal-concurrent-budget
cd "$R"
B=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 4 --mem 8 -- nice -n 19 ionice -c3)
L=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 10 --mem 16 -- nice -n 19 ionice -c3)
step=$1; shift
fail() { echo "$(date -Is) $*" > "$R/$step.FAILED"; exit 1; }
case $step in
build)
  for arm in main branch; do
    [ -e "$R/venv-$arm" ] && continue
    "${B[@]}" ./arms.sh build "$arm" || fail "build $arm"
    ./arms.sh venv "$arm" || fail "venv $arm"
  done ;;
bench)
  E=$R/bench
  "${L[@]}" ./bench.sh dev-cal main - main || fail "dev-cal main"
  "${L[@]}" ./bench.sh dev-cal branch cost cost --expect "$E/dev-cal-main/bench.json" || fail "dev-cal cost"
  "${L[@]}" ./bench.sh dev-cal branch half half --expect "$E/dev-cal-main/bench.json" || fail "dev-cal half"
  "${L[@]}" ./bench.sh dev-smoke main - main || fail "dev-smoke main"
  "${L[@]}" ./bench.sh dev-smoke branch cost cost --expect "$E/dev-smoke-main/bench.json" || fail "dev-smoke cost" ;;
round)
  tag=$1; shift; step=round-$tag
  for arm in "$@"; do "${L[@]}" ./time.sh "$arm" "$tag" "$R/bench/dev-cal-main/dev-cal.yaml" || fail "time $arm $tag"; done ;;
*) echo "unknown $step"; exit 2 ;;
esac
date -Is > "$R/$step.DONE"
