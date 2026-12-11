#!/bin/bash
# SPDX-License-Identifier: MIT
# issue #464 arms at head 564d0cc0: floor1 (READ_FLOOR_WORKERS=1, throwaway), fix, fix+floor1
set -u
R=$HOME/rang-data/outputs/20261210-gemclean-mem-464
WT=$R/wt2
export CARGO_TARGET_DIR=$R/target2 CARGO_BUILD_JOBS=8 GEMCLEAN_MEMORY_KEEP=1
F=core/src/gemclean/input.rs
run() {
  arm=$1
  mkdir -p "$R/tmp-$arm"
  s=$(date +%s)
  (cd "$WT/core" && TMPDIR="$R/tmp-$arm" cargo test --release --test gemclean_memory -- --nocapture --test-threads 1) > "$R/arm-$arm.log" 2>&1
  rc=$?
  echo "$arm rc=$rc wall=$(( $(date +%s)-s ))s $(grep -o 'peak heap [0-9]* bytes without -reorder, [0-9]* with' $R/arm-$arm.log | head -1)" >> $R/arms.log
}
cd "$WT"
git checkout -q -- . && sed -i 's/^const READ_FLOOR_WORKERS: usize = 4;/const READ_FLOOR_WORKERS: usize = 1;/' $F && grep -q "READ_FLOOR_WORKERS: usize = 1" $F && run floor1
git checkout -q -- . && git apply "$R/fix.patch" && run fix
sed -i 's/^const READ_FLOOR_WORKERS: usize = 4;/const READ_FLOOR_WORKERS: usize = 1;/' $F && run fixfloor1
git checkout -q -- . && run head
echo DONE >> $R/arms.log
