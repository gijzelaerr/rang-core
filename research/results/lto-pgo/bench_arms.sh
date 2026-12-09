#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #421: dev_bench arms interleaved round-robin (order rotates per repeat).
# Usage: bench_arms.sh FIXTURE REPS ARM...
set -uo pipefail
B=$HOME/Build/tmp/20261209-lto-pgo
W=$HOME/Worktrees/rang/lto-pgo
fixture=$1; reps=$2; shift 2
arms=("$@")
n=${#arms[@]}
root=$B/bench/$fixture${BENCH_TAG:-}
mkdir -p "$root"
for r in $(seq 1 "$reps"); do
  for k in $(seq 0 $((n - 1))); do
    arm=${arms[$(((k + r - 1) % n))]}
    out=$root/$arm-$r
    [ -e "$out/bench.json" ] && grep -q total_seconds "$out/bench.json" && continue
    rm -rf "$out"
    expect=()
    [ -f "$root/thin-1/bench.json" ] && [ "$out" != "$root/thin-1" ] && expect=(--expect "$root/thin-1/bench.json")
    echo "$(date -Is) start $fixture $arm rep $r"
    "$B/venv-thin/bin/python" "$W/tools/dev_bench.py" "$fixture" \
      --rang-core "$B/venv-$arm/bin/rang-core" --threads 8 --out "$out" "${expect[@]}" \
      > "$root/$arm-$r.out" 2>&1
    echo "$(date -Is) end $fixture $arm rep $r rc $? $(tail -1 "$root/$arm-$r.out")"
  done
done
