#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# k-parallel (research/k-parallel.md section 5): main against the branch on
# dev-cal and dev-smoke (the whole chain), two runs per arm, each run in its
# own shared 8-slot hold (profile.sh, so dev-cal's per-term walls come too).
# The branch venv is built first (6 slots). Run on nash with nohup.
# Usage: measure.sh
set -uo pipefail
H=$(dirname "$(realpath "$0")")
B=$HOME/Build/tmp/20261207-k-parallel
R=$HOME/rang-data/outputs/20261207-k-parallel
M=$B/venv-main; N=$B/venv-branch2
if [ ! -f "$N/BUILD_COMMIT" ]; then
  echo "$(date --iso-8601=seconds) build branch2"
  (cd "$B" && env -u RANG_HEAVY_LOCK_HELD CARGO_BUILD_JOBS=6 \
    RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy RANG_HEAVY_SLOTS=44 \
    RANG_HEAVY_MEM_GB=320 python3 "$HOME/Github/rang/tools/heavy_lock.py" run \
    --slots 6 --mem 16 -- nice -n 19 ionice -c3 /usr/bin/time -f "%e s %M KB" \
    bash build.sh "$HOME/Worktrees/rang/k-parallel" "$N") || exit 1
fi
p() { bash "$H/profile.sh" "$@"; }
p cal-branch-1 "$N" 8 dev-cal --expect "$R/prof-cal-main/bench.json"
p smoke-main-1 "$M" 8 dev-smoke
p smoke-branch-1 "$N" 8 dev-smoke --expect "$R/smoke-main-1/bench.json"
p cal-main-2 "$M" 8 dev-cal
p cal-branch-2 "$N" 8 dev-cal --expect "$R/cal-main-2/bench.json"
p smoke-main-2 "$M" 8 dev-smoke
p smoke-branch-2 "$N" 8 dev-smoke --expect "$R/smoke-main-2/bench.json"
echo "$(date --iso-8601=seconds) measure done"
