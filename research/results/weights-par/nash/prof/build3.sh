#!/bin/bash
set -e
R=$HOME/rang-data/outputs/20261210-weights-par
cd ~/Worktrees/rang/weights-par-prof
for arm in branch main; do
  git checkout -q -- .
  git apply $R/$arm-prof3.patch
  (cd core && cargo build --release --bin gemclean -j 8 2>&1 | tail -1)
  cp core/target/release/gemclean $R/bin/$arm-prof3
done
git checkout -q -- .
