#!/bin/bash
# loop.sh <tag> <n> <par>: the estimate-bound test n times, par copies at once, as lint.sh runs it
R=$HOME/rang-data/outputs/20261210-flaky-tests
cd "$R/src/core" || exit 1
export RUSTUP_TOOLCHAIN=1.93.1 RUST_TEST_THREADS=12 RAYON_NUM_THREADS=1 CARGO_TARGET_DIR="$R/target-test"
cargo test -j 12 --test gemclean_memlimit --no-run 2>&1 | tail -1
bin=$(ls -t $R/target-test/debug/deps/gemclean_memlimit-* | grep -v '\.d$' | head -1)
mkdir -p "$R/logs"
one() { s=$(date +%s.%N); "$bin" estimate_bounds --nocapture > "$R/logs/$1-$2.log" 2>&1; echo "$1-$2 rc $? $(echo "$(date +%s.%N) - $s" | bc) s" >> "$R/logs/$1.done"; }
i=0
while [ $i -lt $2 ]; do
  for k in $(seq 1 $3); do i=$((i+1)); [ $i -le $2 ] && one $1 $i & done; wait
done
echo LOOP_DONE >> "$R/logs/$1.done"
