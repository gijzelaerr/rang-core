#!/bin/bash
# SPDX-License-Identifier: MIT
# multiscale-mask-scale-skip (issue #432) on nash: dev-img-3k image stage. build <arm>
# (src-<arm> a clone of main 98172f21, measure: with measure.patch, branch: with the
# commit) | measure (main with the empty-scale count) | bench <arm>-<rep>... (every run
# against main-1). Each phase under heavy_lock, nice 19, ionice -c3.
set -euo pipefail
R=$HOME/rang-data/outputs/20261209-mask-scale-skip
export UV_INDEX_URL=https://pypi.org/simple
case $1 in
build)
  arm=$2; src=$R/src-$arm
  rm -rf "$R/venv-$arm" "$R/wheel-$arm"
  uv venv -q --python 3.12 "$R/venv-$arm"
  s=$(date +%s.%N)
  (cd "$src" && CARGO_TARGET_DIR="$R/target-$arm" uv tool run --from maturin==1.16.0 \
     maturin build --release --locked --out "$R/wheel-$arm" --interpreter python3)
  uv pip install -q --python "$R/venv-$arm/bin/python" "$R"/wheel-$arm/*.whl
  echo "BUILD $arm $(python3 -c "print(round($(date +%s.%N) - $s, 1))") s"
  rm -rf "$R/target-$arm" ;;
measure)
  rm -f $R/empty-3k.txt
  s=$(date +%s.%N)
  RANG_MEASURE_EMPTY_FILE=$R/empty-3k.txt "$R/venv-measure/bin/python" "$R/src-measure/tools/dev_bench.py" dev-img-3k \
    --rang-core "$R/venv-measure/bin/rang-core" --threads 8 --stages image --out "$R/bench/measure" > $R/bench-measure.out 2>&1 || true
  echo "MEASURE $(python3 -c "print(round($(date +%s.%N) - $s, 1))") s $(tail -1 $R/bench-measure.out)" ;;
bench)
  shift
  for run in "$@"; do
    arm=${run%-*}
    out=$R/bench/$run
    rm -rf "$out"
    expect=()
    [ -f "$R/bench/main-1/bench.json" ] && [ "$run" != main-1 ] && expect=(--expect "$R/bench/main-1/bench.json")
    echo "$(date -Is) start $run"
    "$R/venv-main/bin/python" "$R/src-branch/tools/dev_bench.py" dev-img-3k \
      --rang-core "$R/venv-$arm/bin/rang-core" --threads 8 --out "$out" "${expect[@]}" > "$R/bench/$run.out" 2>&1 || true
    echo "$(date -Is) end $run $(tail -1 "$R/bench/$run.out")"
  done ;;
esac
