#!/bin/bash
# loop-rel.sh <src> <target> <tag> <n> <par>: the estimate-bound test (release, as CI) n times, par at once; MEMLIMIT_SIDE passes through
R=$HOME/rang-data/outputs/20261210-flaky-tests
bin=$(ls -t $R/$2/release/deps/gemclean_memlimit-* | grep -v '\.d$' | head -1)
export RUST_TEST_THREADS=12
mkdir -p "$R/logs"
one() { s=$(date +%s.%N); "$bin" estimate_bounds --nocapture > "$R/logs/$1-$2.log" 2>&1; echo "$1-$2 rc $? $(echo "$(date +%s.%N) - $s" | bc) s" >> "$R/logs/$1.done"; }
i=0
while [ $i -lt $4 ]; do
  for k in $(seq 1 $5); do i=$((i+1)); [ $i -le $4 ] && one $3 $i & done; wait
done
echo LOOP_DONE >> "$R/logs/$3.done"
