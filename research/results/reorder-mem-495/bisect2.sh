#!/bin/bash
# Pass 2 (#495): the issue's invocation (all four tests, default temp dir), 10 runs at
# b9daa170 (main) and d7ffd20f (#465 merged with b9daa170); then one gemclean binary
# (b9daa170) on a kept case.ms, 10 runs unpinned and 10 under taskset -c 0.
set -u
ROOT=$HOME/rang-data/outputs/20261211-reorder-mem-495
WT=$HOME/Worktrees/rang/reorder-mem-495
export CARGO_TARGET_DIR=$WT/target
mkdir -p "$ROOT/logs2" "$ROOT/pin"
for c in d7ffd20f b9daa170; do
  git -C "$WT" checkout -q --detach "$c" || exit 1
  ( cd "$WT/core" && cargo test --release -j 8 --test gemclean_memory --no-run ) > "$ROOT/logs2/build-$c.log" 2>&1 || { echo "BUILD FAIL $c"; continue; }
  for r in $(seq 1 10); do
    ( cd "$WT/core" && cargo test --release -j 8 --test gemclean_memory -- --nocapture ) > "$ROOT/logs2/test-$c-$r.log" 2>&1
    echo "issue-invocation $c run $r rc=$? $(grep -o 'peak heap [0-9]* bytes without -reorder, [0-9]* with' "$ROOT/logs2/test-$c-$r.log")"
  done
done
# Pinning test: binary of b9daa170 (built last above), kept MS of pass 1.
BIN=$WT/target/release/gemclean
MS=$ROOT/tmp/gemclean-reorder-2043597/case.ms
cp "$BIN" "$ROOT/pin/gemclean-b9daa170"
for mode in free pin; do
  for r in $(seq 1 10); do
    out=$ROOT/pin/$mode-$r; mkdir -p "$out/tmp"
    pre=""; [ $mode = pin ] && pre="taskset -c 0"
    $pre "$ROOT/pin/gemclean-b9daa170" -name "$out/g" -size 128 128 -scale 4asec \
      -weight briggs 0 -niter 100000 -mgain 0.9 -auto-threshold 3 -auto-mask 5 \
      -wgridder-accuracy 1e-4 -pol IQUV -join-polarizations -channels-out 4 -join-channels \
      -data-column DATA -no-update-model-required -memory-report -j 2 \
      -reorder -temp-dir "$out/tmp" "$MS" > "$out/log" 2>&1
    rc=$?
    peak=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['memory']['phases'][0]['heap_peak_bytes'])" "$out/g-report.json")
    echo "pinning $mode run $r rc=$rc read peak $peak"
  done
done
echo DONE
