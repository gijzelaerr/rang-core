#!/bin/bash
# SPDX-License-Identifier: MIT
# dev-bench-sdsky-520 (issue #520) on nash, after
# research/results/dev-bench-sd-492's nash.sh. Run root: ~/rang-data/outputs/20261214-devbench-sdsky-520 (removed
# after the measurement).
#   src <commit>   clone and check out
#   build          release wheel into venv (the branch changes no Rust or
#                  package code, so the extension is main's)
#   tool           put the branch's tools/dev_bench.py (copied to the run
#                  root by scp) in the clone; prints its SHA-256
#   bench <n>..    tools/dev_bench.py dev-smoke-sky-sd, run-<n>; from the second
#                  on, hashes against run-1
# The build and each run take the heavy lock (main checkout's copy, shared,
# 8 slots / 24 GB) at nice 19, ionice -c3. Fresh directories only. The
# script deletes nothing.
set -euo pipefail
R=$HOME/rang-data/outputs/20261214-devbench-sdsky-520
LOCK=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 8 --mem 24 --)
NICE=(nice -n 19 ionice -c3)
export UV_INDEX_URL=https://pypi.org/simple
export UV_LINK_MODE=copy
el() { python3 -c "print(round($(date +%s.%N) - $1, 1))"; }
case $1 in
src)
  [ ! -e "$R/src" ] || { echo "$R/src exists"; exit 1; }
  git clone -q https://github.com/gijzelaerr/rang-core.git "$R/src"
  git -C "$R/src" checkout -q "$2"
  echo "SRC $(git -C "$R/src" rev-parse HEAD)" ;;
build)
  for d in venv wheel; do [ ! -e "$R/$d" ] || { echo "$R/$d exists"; exit 1; }; done
  uv venv -q --python 3.12 "$R/venv"
  s=$(date +%s.%N)
  (cd "$R/src" && CARGO_TARGET_DIR="$R/target" "${LOCK[@]}" \
     "${NICE[@]}" uv tool run --from maturin==1.16.0 \
     maturin build --release --locked --out "$R/wheel" --interpreter python3)
  uv pip install -q --python "$R/venv/bin/python" "$R"/wheel/*.whl pyyaml
  echo "BUILD $(git -C "$R/src" rev-parse HEAD) $(el "$s") s" ;;
tool)
  cp "$R/dev_bench.py" "$R/src/tools/dev_bench.py"
  echo "TOOL $(sha256sum "$R/src/tools/dev_bench.py")" ;;
bench)
  shift
  for n in "$@"; do
    expect=()
    [ "$n" = 1 ] || expect=(--expect "$R/run-1/bench.json")
    (cd "$R/src" && "${LOCK[@]}" "${NICE[@]}" "$R/venv/bin/python" \
       tools/dev_bench.py dev-smoke-sky-sd --rang-core "$R/venv/bin/rang-core" \
       --threads 8 --out "$R/run-$n" "${expect[@]}")
    cp "$R/run-$n/run/selfcal/summary.json" "$R/run-$n/selfcal-summary.json"
    echo "BENCH $n done"
  done ;;
esac
