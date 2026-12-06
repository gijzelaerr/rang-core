#!/usr/bin/env bash
# fixture.sh FIXTURE ARM... ; ARM = <build>:<label>:<expect-label or ->[:--set ...]
# every arm runs main's tools/dev_bench.py with --threads 8; build = main | v050
set -uo pipefail
fx=$1; shift
R=$HOME/rang-data/outputs/20261206-bench-v050/$fx
DB=$HOME/Worktrees/rang/bench-v050-main/tools/dev_bench.py
mkdir -p $R
for spec in "$@"; do
  IFS=: read -r build label expect extra <<< "$spec"
  V=$HOME/Worktrees/rang/bench-v050-$build/.venv/bin
  args=()
  [ "$expect" != - ] && args+=(--expect $R/$expect/bench.json)
  [ -n "$extra" ] && args+=(--set "$extra")
  echo "## $(date +%H:%M:%S) $fx $label ($build) ${args[*]}"
  $V/python $DB $fx --rang-core $V/rang-core --threads 8 --out $R/$label "${args[@]}"
  echo "   exit $?"
done
echo FIXTURE-DONE $fx
