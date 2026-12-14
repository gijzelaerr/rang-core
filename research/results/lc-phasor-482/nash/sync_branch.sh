#!/bin/bash
# Issue #482 (phasor recurrence): the branch worktree on nash is origin/main
# plus the branch's diff, read from stdin (no push before the work is done).
# Usage: git diff origin/main | ssh nash bash sync_branch.sh
set -euo pipefail
R=$HOME/rang-data/outputs/20261214-lc-phasor-482
BASE=$(cat "$R/logs/base.sha")
[ -d "$R/wt-branch" ] || git -C "$HOME/Github/rang" worktree add -q --detach "$R/wt-branch" "$BASE"
cd "$R/wt-branch"
git reset -q --hard "$BASE"
git clean -fdq
git apply --whitespace=nowarn -
git status --short | wc -l
