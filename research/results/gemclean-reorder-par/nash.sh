#!/bin/bash
# SPDX-License-Identifier: MIT
# gemclean-reorder-par (issue #447) on nash: a joined-polarisation GeMClean
# image (-pol IQUV -join-polarizations, so -reorder) of dev-smoke's MS, main
# against the branch, arms interleaved; every run's FITS hashed and compared
# with main-1's. Run root: ~/rang-data/outputs/20261210-gemclean-reorder-par.
# Phases: src <arm> <commit> | build <arm> | img <arm>-<rep>... | memtest <arm>
# Each build and run takes the heavy lock (main checkout's copy) at nice 19,
# ionice -c3. Fresh directories only: a phase fails if its output exists.
set -euo pipefail
R=$HOME/rang-data/outputs/20261210-gemclean-reorder-par
LOCK=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run)
NICE=(nice -n 19 ionice -c3)
export UV_INDEX_URL=https://pypi.org/simple
# The image: dev-smoke's target field (FIELD 3, ILTJ153010, 148,428 rows),
# DATA, 1536^2 at 6", two joined channels, IQUV joined, D's weighting.
ARGS=(-size 1536 1536 -scale 6asec -weight briggs -0.3 -niter 2000 -mgain 0.9
      -auto-threshold 3 -channels-out 2 -join-channels -pol IQUV -join-polarizations -reorder
      -data-column DATA -no-update-model-required -j 8)
case $1 in
src)
  arm=$2; commit=$3
  [ ! -e "$R/src-$arm" ] || { echo "$R/src-$arm exists"; exit 1; }
  git clone -q https://github.com/gijzelaerr/rang-core.git "$R/src-$arm"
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
img)
  shift
  mkdir -p "$R/img"
  for run in "$@"; do
    arm=${run%-*}
    out=$R/img/$run
    [ ! -e "$out" ] || { echo "$out exists"; exit 1; }
    mkdir -p "$out/tmp"
    echo "$(date -Is) start $run"
    s=$(date +%s.%N)
    "${LOCK[@]}" --slots 8 --mem 24 -- "${NICE[@]}" /usr/bin/time -v -o "$out/time.txt" \
      "$R/venv-$arm/bin/gemclean" -name "$out/img" "${ARGS[@]}" -field 3 \
      -temp-dir "$out/tmp" "$R/dev-smoke.ms" > "$out/gemclean.log" 2>&1 || echo "RC $?" >> "$out/gemclean.log"
    wall=$(python3 -c "print(round($(date +%s.%N) - $s, 1))")
    (cd "$out" && sha256sum img*.fits > fits.sha256)
    read_s=$(python3 -c "import json;print(json.load(open('$out/img-report.json'))['seconds']['read'])")
    rss=$(awk -F': ' '/Maximum resident/{print $2}' "$out/time.txt")
    el=$(awk -F': ' '/Elapsed/{print $2}' "$out/time.txt")
    same=-
    [ "$run" = main-1 ] || { cmp -s "$out/fits.sha256" "$R/img/main-1/fits.sha256" && same=equal || same=DIFFER; }
    echo "$(date -Is) end $run read $read_s s, wall $wall s (time $el), peak RSS $rss kB, FITS vs main-1 $same" | tee -a "$R/img/summary.txt"
  done ;;
memtest)
  arm=$2
  (cd "$R/src-$arm/core" && CARGO_TARGET_DIR="$R/target-$arm-test" "${LOCK[@]}" --slots 8 --mem 16 -- \
     "${NICE[@]}" cargo test --release --test gemclean_memory -- --nocapture) > "$R/memtest-$arm.log" 2>&1 \
     && echo "MEMTEST $arm ok" || echo "MEMTEST $arm FAILED" ;;
esac
