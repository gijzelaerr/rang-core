#!/bin/bash
# SPDX-License-Identifier: MIT
# gemclean-read-floor (issue #453) on nash: dev-smoke and dev-img-3k, main
# against the branch, arms interleaved, every run's hashes checked against its
# fixture's main-1. Run root: ~/rang-data/outputs/20261210-gemclean-read-floor.
# Phases: src <arm> <commit> [bundle] | build <arm> | bench <fixture> <arm>-<rep>...
# (the branch came over as a git bundle before it was pushed:
# `src branch d4353f8f floor.bundle`)
# Each build and run takes the heavy lock (main checkout's copy) at nice 19,
# ionice -c3. Fresh directories only: a phase fails if its output exists.
set -euo pipefail
R=$HOME/rang-data/outputs/20261210-gemclean-read-floor
LOCK=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run)
NICE=(nice -n 19 ionice -c3)
export UV_INDEX_URL=https://pypi.org/simple
case $1 in
src)
  arm=$2; commit=$3; bundle=${4:-}
  [ ! -e "$R/src-$arm" ] || { echo "$R/src-$arm exists"; exit 1; }
  git clone -q https://github.com/gijzelaerr/rang-core.git "$R/src-$arm"
  [ -z "$bundle" ] || git -C "$R/src-$arm" fetch -q "$R/$bundle" gemclean-read-floor
  git -C "$R/src-$arm" checkout -q "$commit"
  echo "SRC $arm $(git -C "$R/src-$arm" rev-parse HEAD)" ;;
build)
  arm=$2
  for d in venv wheel; do [ ! -e "$R/$d-$arm" ] || { echo "$R/$d-$arm exists"; exit 1; }; done
  uv venv -q --python 3.12 "$R/venv-$arm"
  s=$(date +%s.%N)
  (cd "$R/src-$arm" && CARGO_TARGET_DIR="$R/target-$arm" "${LOCK[@]}" --slots 8 --mem 16 -- \
     "${NICE[@]}" uv tool run --from maturin==1.16.0 \
     maturin build --release --locked --out "$R/wheel-$arm" --interpreter python3)
  uv pip install -q --python "$R/venv-$arm/bin/python" "$R"/wheel-$arm/*.whl
  echo "BUILD $arm $(python3 -c "print(round($(date +%s.%N) - $s, 1))") s" ;;
bench)
  fx=$2; shift 2
  mkdir -p "$R/bench/$fx"
  for run in "$@"; do
    arm=${run%-*}
    out=$R/bench/$fx/$run
    [ ! -e "$out" ] || { echo "$out exists"; exit 1; }
    expect=()
    [ "$run" != main-1 ] && expect=(--expect "$R/bench/$fx/main-1/bench.json")
    echo "$(date -Is) start $fx $run"
    "${LOCK[@]}" --slots 8 --mem 24 -- "${NICE[@]}" \
      "$R/venv-main/bin/python" "$R/src-branch/tools/dev_bench.py" "$fx" \
      --rang-core "$R/venv-$arm/bin/rang-core" --threads 8 --out "$out" "${expect[@]}" \
      > "$R/bench/$fx/$run.out" 2>&1 || true
    echo "$(date -Is) end $fx $run $(tail -1 "$R/bench/$fx/$run.out")"
  done ;;
esac
