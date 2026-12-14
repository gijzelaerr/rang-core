#!/bin/bash
# Issue #482 (phasor recurrence): record the lightcurve reference of
# linux-x86_64 on nash. The branch arrives as a git bundle (no push before
# the references are complete); the worktree is detached at its tip.
# Usage: nohup record_reference.sh   (bundle at <run root>/branch.bundle)
set -uo pipefail
. ~/.rang-env.sh
export UV_LINK_MODE=copy
R=$HOME/rang-data/outputs/20261214-lc-phasor-482
HOLD="python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 10 --mem 24 -- nice -n 19 ionice -c3"
cd "$HOME/Github/rang"
git fetch -q "$R/branch.bundle" lc-phasor-482
git worktree add -q --detach "$R/wt-branch" FETCH_HEAD
git -C "$R/wt-branch" rev-parse HEAD > "$R/logs/head.sha"
/usr/bin/time -v -o "$R/logs/build.time" $HOLD bash "$R/scripts/build_arm.sh" "$R/wt-branch" > "$R/logs/build.log" 2>&1
echo "build rc=$?" >> "$R/logs/record.txt"
cd "$R/wt-branch"
export RAYON_NUM_THREADS=10 OMP_NUM_THREADS=10
unset RANG_LIGHTCURVE_METHOD
$HOLD .venv/bin/python tools/output_hash_gate.py --add > "$R/logs/add.txt" 2>&1
echo "add rc=$?" >> "$R/logs/record.txt"
$HOLD .venv/bin/python tools/output_hash_gate.py > "$R/logs/compare.txt" 2>&1
echo "compare rc=$?" >> "$R/logs/record.txt"
echo done >> "$R/logs/record.txt"
