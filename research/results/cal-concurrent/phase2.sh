#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #82 evidence: wheels of base (main fc26816a) and branch, dev_bench
# identity on dev-cal and dev-smoke (branch --expect base), then the timed
# runs (timing.sh). PHASE2.DONE (or PHASE2.FAILED) marks the end.
set -uo pipefail
R=$HOME/rang-data/outputs/20261210-cal-concurrent
cd "$R"
B=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 4 --mem 8 -- nice -n 19 ionice -c3)
L=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 10 --mem 16 -- nice -n 19 ionice -c3)
fail() { echo "$(date -Is) $*" > "$R/PHASE2.FAILED"; exit 1; }
for arm in base branch; do
  [ -e "$R/venv-$arm" ] && continue
  "${B[@]}" ./arms.sh build "$arm" || fail "build $arm"
  ./arms.sh venv "$arm" || fail "venv $arm"
done
for fx in dev-cal dev-smoke; do
  "${L[@]}" ./prof.sh "$fx" base p2 || fail "bench $fx base"
  "${L[@]}" ./prof.sh "$fx" branch p2 --expect "$R/prof/$fx-base-p2/bench.json" || fail "bench $fx branch"
done
./timing.sh "$R/prof/dev-cal-base-p2/dev-cal.yaml" || fail timing
date -Is > "$R/PHASE2.DONE"
