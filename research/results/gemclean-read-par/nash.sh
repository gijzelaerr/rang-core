#!/bin/bash
# SPDX-License-Identifier: MIT
# gemclean-read-par (issue #440) on nash: dev-img-3k and dev-smoke, main
# against the branch, arms interleaved in one invocation, every run's hashes
# checked against its fixture's first main run. The run root is the task's
# own (~/rang-data/outputs/20261209-gemclean-read-par).
# Phases: build <arm> | bench <fixture> <threads> <arm>-<rep>...
set -euo pipefail
R=$HOME/rang-data/outputs/20261209-gemclean-read-par
export UV_INDEX_URL=https://pypi.org/simple
case $1 in
build)
  arm=$2
  rm -rf "$R/venv-$arm" "$R/wheel-$arm"
  uv venv -q --python 3.12 "$R/venv-$arm"
  s=$(date +%s.%N)
  (cd "$R/src-$arm" && CARGO_TARGET_DIR="$R/target-$arm" uv tool run --from maturin==1.16.0 \
     maturin build --release --locked --out "$R/wheel-$arm" --interpreter python3)
  uv pip install -q --python "$R/venv-$arm/bin/python" "$R"/wheel-$arm/*.whl
  echo "BUILD $arm $(python3 -c "print(round($(date +%s.%N) - $s, 1))") s" ;;
bench)
  fx=$2; threads=$3; shift 3
  for run in "$@"; do
    arm=${run%-*}
    out=$R/bench/$fx/$run
    rm -rf "$out"
    expect=()
    [ -f "$R/bench/$fx/main-1/bench.json" ] && [ "$run" != main-1 ] && \
      expect=(--expect "$R/bench/$fx/main-1/bench.json")
    echo "$(date -Is) start $fx $run"
    "$R/venv-main/bin/python" "$R/src-branch/tools/dev_bench.py" "$fx" \
      --rang-core "$R/venv-$arm/bin/rang-core" --threads "$threads" --out "$out" "${expect[@]}" \
      > "$R/bench/$fx/$run.out" 2>&1 || true
    echo "$(date -Is) end $fx $run $(tail -1 "$R/bench/$fx/$run.out")"
  done ;;
esac
