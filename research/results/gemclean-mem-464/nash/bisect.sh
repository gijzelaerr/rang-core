#!/bin/bash
# SPDX-License-Identifier: MIT
# issue #464 bisect: -no-reorder / -reorder peak heap of gemclean_memory's reorder test per merge
set -u
R=$HOME/rang-data/outputs/20261210-gemclean-mem-464
WT=$R/wt
export CARGO_TARGET_DIR=$R/target CARGO_BUILD_JOBS=8
cd "$WT/core" || exit 1
for c in "$@"; do
  git -C "$WT" checkout -q --detach "$c" || { echo "checkout $c failed" >> $R/bisect.log; continue; }
  s=$(date +%s)
  cargo test --release --test gemclean_memory -- --nocapture --test-threads 1 > "$R/mem-$c.log" 2>&1
  rc=$?
  e=$(date +%s)
  echo "$c rc=$rc wall=$((e-s))s $(grep -o 'peak heap [0-9]* bytes without -reorder, [0-9]* with' $R/mem-$c.log | head -1)" >> $R/bisect.log
done
echo DONE >> $R/bisect.log
