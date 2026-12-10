#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# The determinism matrix's averaged arm (issue #468) on A1 small, once with
# the branch's build and once with main's: base --average at t1-p1 and the
# default limit, then t4 at the default limit and t4 and t1 at LIMIT GiB.
# The tool is the branch's (src of the branch build) in both; `rang` is each
# build's. matrix.sh LIMIT
set -uo pipefail
R=$HOME/rang-data/outputs/20261210-avg-determinism
cd "$R"
lim=$1
L1=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 2 --mem 4 -- nice -n 19 ionice -c3)
L4=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 4 --mem 4 -- nice -n 19 ionice -c3)
T=$R/branch/src/tools/determinism_matrix.py
for tag in branch main; do
  O=$R/matrix-$tag
  P=$R/$tag/venv/bin/python
  s=$(date +%s)
  "${L1[@]}" "$P" "$T" generate "$O" --workers 2 > "matrix-$tag.log" 2>&1
  "${L1[@]}" "$P" "$T" base "$O" --average >> "matrix-$tag.log" 2>&1
  "${L4[@]}" "$P" "$T" run "$O" t4-p1-avg "t4-p1-m$lim-avg" >> "matrix-$tag.log" 2>&1
  "${L1[@]}" "$P" "$T" run "$O" "t1-p1-m$lim-avg" >> "matrix-$tag.log" 2>&1
  "$P" "$T" report "$O" > "matrix-$tag.md" 2>&1
  echo "matrix $tag limit $lim $(( $(date +%s) - s )) s" >> times.txt
done
date -Is > matrix.DONE
