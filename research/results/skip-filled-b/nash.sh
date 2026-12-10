#!/bin/bash
# SPDX-License-Identifier: MIT
# skip-filled-b (issue #92, research/skip-filled-b.md) on nash.
# Run root: ~/rang-data/outputs/20261210-skip-filled-b.
# Phases:
#   src <arm> <commit>     clone rang-core at <commit> into src-<arm>
#   build <arm>            wheel and venv-<arm> (heavy lock, 8 slots)
#   score <D|H>            score.py on the gate run's tables (read only)
#   bench <run>...         dev-cal through dev_bench.py; runs main-1, off-1,
#                          on-xd-1 (Xf, Df on), on-kxd-1 (KCROSS, Xf, Df on)
# Every build and run takes the heavy lock (main checkout's copy) at nice 19,
# ionice -c3. Fresh directories only: a phase fails if its output exists.
set -euo pipefail
R=$HOME/rang-data/outputs/20261210-skip-filled-b
G=$HOME/rang-data/outputs/uhf-gate-20261126
LOCK=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run)
NICE=(nice -n 19 ionice -c3)
export UV_INDEX_URL=https://pypi.org/simple
# D's polcal terms (cfg/uhf-dev.yaml) with the option on Xf and Df, and on KCROSS too.
XD='calibrate.polcal.terms=[
 {type: Gpol, name: Gpol, solint: 60s, calmode: p, parang: true, preapply: [K, G, B], interp: [linear, linear, linear]},
 {type: KCROSS, name: Kcross, solint: inf, parang: true, preapply: [K, G, B, Gpol], interp: [linear, linear, linear, linear]},
 {type: Xf, name: Xf, solint: inf, combine: scan, parang: true, skip_filled_b: true, preapply: [K, G, B, Gpol, Kcross], interp: [linear, linear, linear, linear, nearest]},
 {type: Df, name: Df, field: [fcal], solint: inf, combine: scan, parang: true, skip_filled_b: true, clip: [-0.6, 0.6], preapply: [K, G, B, Kcross, Xf], interp: [linear, linear, linear, nearest, nearest]}]'
KXD=${XD/"parang: true, preapply: [K, G, B, Gpol], interp"/"parang: true, skip_filled_b: true, preapply: [K, G, B, Gpol], interp"}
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
score)
  run=$2; ms=$(ls -d "$G/$run"/*.ms | head -1)
  out=$R/score-$run.json
  [ ! -e "$out" ] || { echo "$out exists"; exit 1; }
  /usr/bin/time -v -o "$R/time-score-$run.txt" "${LOCK[@]}" --slots 1 --mem 4 -- "${NICE[@]}" \
    "$R/venv-branch/bin/python" "$R/src-branch/research/results/skip-filled-b/score.py" \
    "$G/$run/R" "$ms" "$run" > "$out" ;;
bench)
  shift
  mkdir -p "$R/bench"
  for run in "$@"; do
    out=$R/bench/$run
    [ ! -e "$out" ] || { echo "$out exists"; exit 1; }
    case $run in
      main-*) venv=main; extra=() ;;
      off-*) venv=branch; extra=(--expect "$R/bench/main-1/bench.json") ;;
      on-xd-*) venv=branch; extra=(--set "$XD") ;;
      on-kxd-*) venv=branch; extra=(--set "$KXD") ;;
    esac
    echo "$(date -Is) start $run"
    "${LOCK[@]}" --slots 8 --mem 24 -- "${NICE[@]}" \
      "$R/venv-$venv/bin/python" "$R/src-branch/tools/dev_bench.py" dev-cal \
      --rang-core "$R/venv-$venv/bin/rang-core" --threads 8 --out "$out" "${extra[@]}" \
      > "$R/bench/$run.out" 2>&1 || true
    echo "$(date -Is) end $run $(tail -1 "$R/bench/$run.out")"
  done ;;
esac
