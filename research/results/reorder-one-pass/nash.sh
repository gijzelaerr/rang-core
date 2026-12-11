#!/bin/bash
# SPDX-License-Identifier: MIT
# reorder-one-pass (issue #465) on nash: GeMClean images of dev-smoke's MS,
# main against the branch, arms interleaved; every run's FITS hashed and
# compared with the same configuration's main-1. Run root:
# ~/rang-data/outputs/20261210-reorder-one-pass.
# Phases: src <arm> <commit> | build <arm> | img <cfg>-<arm>-<rep>... |
#         memtest <arm>
# Configurations: iquv (-pol IQUV -join-polarizations, -reorder; #447's run),
# mf (-pol IQUV -reorder without joined polarisations: one weight grid of all
# four polarisations), i (-pol I).
# Each build and run takes the heavy lock (main checkout's copy) at nice 19,
# ionice -c3. Fresh directories only: a phase fails if its output exists.
set -euo pipefail
R=$HOME/rang-data/outputs/20261210-reorder-one-pass
LOCK=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run)
NICE=(nice -n 19 ionice -c3)
export UV_INDEX_URL=https://pypi.org/simple
# dev-smoke's target field (FIELD 3, ILTJ153010, 148,428 rows), DATA,
# 1536^2 at 6", two joined channels, D's weighting.
BASE=(-size 1536 1536 -scale 6asec -weight briggs -0.3 -niter 2000 -mgain 0.9
      -auto-threshold 3 -channels-out 2 -join-channels
      -data-column DATA -no-update-model-required -j 8)
cfg_args() {
  case $1 in
    iquv) echo "-pol IQUV -join-polarizations -reorder" ;;
    mf) echo "-pol IQUV -reorder" ;;
    i) echo "-pol I" ;;
    *) echo "unknown configuration $1" >&2; exit 1 ;;
  esac
}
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
    cfg=${run%%-*}; rest=${run#*-}; arm=${rest%-*}
    read -r -a EXTRA <<< "$(cfg_args "$cfg")"
    out=$R/img/$run
    [ ! -e "$out" ] || { echo "$out exists"; exit 1; }
    mkdir -p "$out/tmp"
    echo "$(date -Is) start $run"
    s=$(date +%s.%N)
    "${LOCK[@]}" --slots 8 --mem 24 -- "${NICE[@]}" /usr/bin/time -v -o "$out/time.txt" \
      "$R/venv-$arm/bin/gemclean" -name "$out/img" "${BASE[@]}" "${EXTRA[@]}" -field 3 \
      -temp-dir "$out/tmp" "$R/dev-smoke.ms" > "$out/gemclean.log" 2>&1 || echo "RC $?" >> "$out/gemclean.log"
    wall=$(python3 -c "print(round($(date +%s.%N) - $s, 1))")
    (cd "$out" && sha256sum img*.fits > fits.sha256)
    nfits=$(wc -l < "$out/fits.sha256")
    read_s=$(python3 -c "import json;print(json.load(open('$out/img-report.json'))['seconds']['read'])")
    gwall=$(python3 -c "import json;print(json.load(open('$out/img-report.json'))['seconds']['wall'])")
    rss=$(awk -F': ' '/Maximum resident/{print $2}' "$out/time.txt")
    same=-
    [ "$run" = "$cfg-main-1" ] || { cmp -s "$out/fits.sha256" "$R/img/$cfg-main-1/fits.sha256" && same=equal || same=DIFFER; }
    echo "$(date -Is) end $run read $read_s s, gemclean wall $gwall s, process wall $wall s, peak RSS $rss kB, $nfits FITS vs $cfg-main-1 $same" | tee -a "$R/img/summary.txt"
  done ;;
memtest)
  arm=$2
  (cd "$R/src-$arm/core" && CARGO_TARGET_DIR="$R/target-$arm-test" "${LOCK[@]}" --slots 8 --mem 16 -- \
     "${NICE[@]}" cargo test --release --test gemclean_memory -- --nocapture) > "$R/memtest-$arm.log" 2>&1 \
     && echo "MEMTEST $arm ok" || echo "MEMTEST $arm FAILED" ;;
esac
