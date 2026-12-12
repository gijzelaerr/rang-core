#!/bin/bash
# SPDX-License-Identifier: MIT
# weights-split-496 (issue #496) on nash: main (37cc0ca6, origin/main + #470)
# against the branch. Run root: ~/rang-data/outputs/20261211-weights-split-496
# (removed after the measurement). Phases:
#   src <arm> <commit> [bundle]   clone, then check out (branch as a git bundle)
#   build <arm>                   release wheel into venv-<arm>
#   unit                          cargo test of the bit-for-bit unit tests
#   gem <label> <arm> <flags..>   gemclean on a copy of dev-smoke's MS (target,
#                                 field 3), FITS kept: uniform (MF) and nomf
#   bench <fixture> <arm>-<rep>.. tools/dev_bench.py, hashes against main-1
# Each build and run takes the heavy lock (main checkout's copy) at nice 19,
# ionice -c3. Fresh directories only: a phase fails if its output exists.
set -euo pipefail
R=$HOME/rang-data/outputs/20261211-weights-split-496
LOCK=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run)
NICE=(nice -n 19 ionice -c3)
export UV_INDEX_URL=https://pypi.org/simple
case $1 in
src)
  arm=$2; commit=$3; bundle=${4:-}
  [ ! -e "$R/src-$arm" ] || { echo "$R/src-$arm exists"; exit 1; }
  git clone -q https://github.com/gijzelaerr/rang-core.git "$R/src-$arm"
  [ -z "$bundle" ] || git -C "$R/src-$arm" fetch -q "$R/$bundle" weights-split-496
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
unit)
  s=$(date +%s.%N)
  (cd "$R/src-branch/core" && CARGO_TARGET_DIR="$R/target-test" "${LOCK[@]}" --slots 8 --mem 16 -- \
     "${NICE[@]}" cargo test --release --locked --lib -j 8 -- weights:: split_channels)
  echo "UNIT $(python3 -c "print(round($(date +%s.%N) - $s, 1))") s" ;;
gem)
  label=$2; arm=$3; shift 3
  ms=$R/gem/dev-smoke.ms
  [ -e "$ms" ] || { mkdir -p "$R/gem"; cp -r "$HOME/rang-data/dev-fixtures/dev-smoke/dev-smoke.ms" "$ms"; }
  out=$R/gem/$label-$arm
  [ ! -e "$out" ] || { echo "$out exists"; exit 1; }
  mkdir "$out"
  s=$(date +%s.%N)
  rc=0
  "${LOCK[@]}" --slots 8 --mem 16 -- "${NICE[@]}" "$R/venv-$arm/bin/gemclean" \
    -name "$out/img" -size 1536 1536 -scale 6asec "$@" -niter 2000 -mgain 0.9 \
    -auto-threshold 3 -channels-out 2 -join-channels -data-column DATA \
    -no-update-model-required -j 8 -field 3 "$ms" > "$out/out.txt" 2>&1 || rc=$?
  echo "GEM $label $arm rc $rc $(python3 -c "print(round($(date +%s.%N) - $s, 1))") s" ;;
bench)
  fx=$2; shift 2
  mkdir -p "$R/bench/$fx"
  for run in "$@"; do
    arm=${run%-*}
    out=$R/bench/$fx/$run
    [ ! -e "$out" ] || { echo "$out exists"; exit 1; }
    expect=()
    [ "$run" != main-1 ] && expect=(--expect "$R/bench/$fx/main-1/bench.json")
    mem=16; [ "$fx" = dev-img-3k ] && mem=24
    echo "$(date -Is) start $fx $run"
    "${LOCK[@]}" --slots 8 --mem $mem -- "${NICE[@]}" \
      "$R/venv-main/bin/python" "$R/src-branch/tools/dev_bench.py" "$fx" \
      --rang-core "$R/venv-$arm/bin/rang-core" --threads 8 --out "$out" "${expect[@]}" \
      > "$R/bench/$fx/$run.out" 2>&1 || true
    echo "$(date -Is) end $fx $run $(tail -1 "$R/bench/$fx/$run.out")"
  done ;;
esac
