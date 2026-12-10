#!/bin/bash
# SPDX-License-Identifier: MIT
# skip-filled-b (issue #92) after merging main (#82 concurrent calibrate,
# #436, #446, #453): dev-cal identity with the option off, and the option on
# concurrent against serial. Run root: ~/rang-data/outputs/20261210-skip-filled-b-2.
# Phases:
#   src <arm> <ref>   clone rang-core (origin/main), fetch sfb2.bundle, check out <ref>
#   build <arm>       wheel and venv-<arm> (heavy lock, 10 slots)
#   bench <run>...    dev-cal through dev_bench.py: main-1 (main 2813d0fc),
#                     off-1 (merged branch, --expect main-1), on-c-1 (KCROSS,
#                     Xf, Df skip_filled_b, concurrent), on-s-1 (the same,
#                     RANG_CAL_CONCURRENT=0, --expect on-c-1)
# Every build and run takes the heavy lock (main checkout's copy) at nice 19,
# ionice -c3. Fresh directories only: a phase fails if its output exists.
set -euo pipefail
R=$HOME/rang-data/outputs/20261210-skip-filled-b-2
LOCK=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 10 --mem 16 --)
NICE=(nice -n 19 ionice -c3)
export UV_INDEX_URL=https://pypi.org/simple
# D's polcal terms (cfg/uhf-dev.yaml) with the option on KCROSS, Xf and Df.
ON='calibrate.polcal.terms=[
 {type: Gpol, name: Gpol, solint: 60s, calmode: p, parang: true, preapply: [K, G, B], interp: [linear, linear, linear]},
 {type: KCROSS, name: Kcross, solint: inf, parang: true, skip_filled_b: true, preapply: [K, G, B, Gpol], interp: [linear, linear, linear, linear]},
 {type: Xf, name: Xf, solint: inf, combine: scan, parang: true, skip_filled_b: true, preapply: [K, G, B, Gpol, Kcross], interp: [linear, linear, linear, linear, nearest]},
 {type: Df, name: Df, field: [fcal], solint: inf, combine: scan, parang: true, skip_filled_b: true, clip: [-0.6, 0.6], preapply: [K, G, B, Kcross, Xf], interp: [linear, linear, linear, nearest, nearest]}]'
case $1 in
src)
  arm=$2; ref=$3
  [ ! -e "$R/src-$arm" ] || { echo "$R/src-$arm exists"; exit 1; }
  git clone -q https://github.com/gijzelaerr/rang-core.git "$R/src-$arm"
  git -C "$R/src-$arm" fetch -q "$R/sfb2.bundle" "+refs/heads/*:refs/remotes/bundle/*"
  git -C "$R/src-$arm" checkout -q "bundle/$ref"
  echo "SRC $arm $(git -C "$R/src-$arm" rev-parse HEAD)" ;;
build)
  arm=$2
  for d in venv wheel; do [ ! -e "$R/$d-$arm" ] || { echo "$R/$d-$arm exists"; exit 1; }; done
  uv venv -q --python 3.12 "$R/venv-$arm"
  s=$(date +%s.%N)
  (cd "$R/src-$arm" && CARGO_TARGET_DIR="$R/target-$arm" "${LOCK[@]}" \
     "${NICE[@]}" uv tool run --from maturin==1.16.0 \
     maturin build --release --locked --out "$R/wheel-$arm" --interpreter python3)
  uv pip install -q --python "$R/venv-$arm/bin/python" "$R"/wheel-$arm/*.whl
  echo "BUILD $arm $(python3 -c "print(round($(date +%s.%N) - $s, 1))") s" ;;
bench)
  shift
  mkdir -p "$R/bench"
  for run in "$@"; do
    out=$R/bench/$run
    [ ! -e "$out" ] || { echo "$out exists"; exit 1; }
    envs=()
    case $run in
      main-*) venv=main; extra=() ;;
      off-*) venv=branch; extra=(--expect "$R/bench/main-1/bench.json") ;;
      on-c-*) venv=branch; extra=(--set "$ON") ;;
      on-s-*) venv=branch; envs=(RANG_CAL_CONCURRENT=0)
              extra=(--set "$ON" --expect "$R/bench/on-c-1/bench.json") ;;
    esac
    echo "$(date -Is) start $run"
    env "${envs[@]}" "${LOCK[@]}" "${NICE[@]}" \
      "$R/venv-$venv/bin/python" "$R/src-branch/tools/dev_bench.py" dev-cal \
      --rang-core "$R/venv-$venv/bin/rang-core" --threads 8 --out "$out" "${extra[@]}" \
      > "$R/bench/$run.out" 2>&1 || true
    echo "$(date -Is) end $run $(tail -1 "$R/bench/$run.out")"
  done ;;
esac
