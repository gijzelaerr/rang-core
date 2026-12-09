#!/bin/bash
# SPDX-License-Identifier: MIT
# multiscale-mask-rows (issue #412) on nash: dev-img-3k's image stage (D's
# multiscale settings with -auto-mask 5), main against the branch, arms
# interleaved in one invocation, every arm's hashes checked against main's
# first run. Phases: build <arm> <checkout> | bench <reps>.
set -euo pipefail
B=$HOME/Build/tmp/20261209-mask-rows
export UV_INDEX_URL=https://pypi.org/simple
case $1 in
build)
  arm=$2; src=$3
  rm -rf "$B/venv-$arm" "$B/wheel-$arm"
  uv venv -q --python 3.12 "$B/venv-$arm"
  s=$(date +%s.%N)
  (cd "$src" && CARGO_TARGET_DIR="$B/target-$arm" uv tool run --from maturin==1.16.0 \
     maturin build --release --locked --out "$B/wheel-$arm" --interpreter python3)
  uv pip install -q --python "$B/venv-$arm/bin/python" "$B"/wheel-$arm/*.whl
  echo "BUILD $arm $(python3 -c "print(round($(date +%s.%N) - $s, 1))") s"
  rm -rf "$B/target-$arm" ;;
bench)
  # bench <arm>-<rep>...: in the order given; every run's hashes are checked
  # against main-1 (the branch's venv is venv-branch).
  shift
  for run in "$@"; do
    arm=${run%-*}
    out=$B/bench/$run
    rm -rf "$out"
    expect=()
    [ -f "$B/bench/main-1/bench.json" ] && [ "$run" != main-1 ] &&       expect=(--expect "$B/bench/main-1/bench.json")
    echo "$(date -Is) start $run"
    "$B/venv-main/bin/python" "$B/src-branch/tools/dev_bench.py" dev-img-3k       --rang-core "$B/venv-$arm/bin/rang-core" --threads 8 --out "$out" "${expect[@]}"       > "$B/bench/$run.out" 2>&1 || true
    echo "$(date -Is) end $run $(tail -1 "$B/bench/$run.out")"
  done ;;
esac
