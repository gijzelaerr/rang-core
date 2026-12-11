#!/bin/bash
# Bisect gemclean_memory -reorder peak over first-parent merges (#495).
set -u
ROOT=$HOME/rang-data/outputs/20261211-reorder-mem-495
WT=$HOME/Worktrees/rang/reorder-mem-495
export CARGO_TARGET_DIR=$WT/target
export TMPDIR=$ROOT/tmp
export GEMCLEAN_MEMORY_KEEP=1
mkdir -p "$TMPDIR" "$ROOT/logs"
for c in c872c33e 135d3a53 c0dc19df 517f1151 61c33739 b9daa170; do
  git -C "$WT" checkout -q --detach "$c" || exit 1
  ( cd "$WT/core" && cargo test --release -j 8 --test gemclean_memory --no-run ) > "$ROOT/logs/build-$c.log" 2>&1 || { echo "BUILD FAIL $c"; continue; }
  for r in 1 2 3; do
    ( cd "$WT/core" && /usr/bin/time -v cargo test --release -j 8 --test gemclean_memory -- --nocapture --test-threads 1 reorder_keeps ) > "$ROOT/logs/test-$c-$r.log" 2>&1
    echo "$c run $r rc=$? $(grep -o 'peak heap [0-9]* bytes without -reorder, [0-9]* with' "$ROOT/logs/test-$c-$r.log")"
    grep -o 'kept .*' "$ROOT/logs/test-$c-$r.log"
  done
done
echo DONE
