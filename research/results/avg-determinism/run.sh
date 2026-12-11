#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #468 on dev-cal: main (564d0cc0) against the branch, and the branch at
# data.memory_limit_gb 2.4 against its default. Each step is its own
# heavy-lock hold at nice 19 / ionice -c3.
# run.sh build TAG COMMIT | run.sh arm NAME TAG THREADS [-- dev_bench args...]
set -uo pipefail
R=$HOME/rang-data/outputs/20261210-avg-determinism
cd "$R"
L=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 10 --mem 16 -- nice -n 19 ionice -c3)
B=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 4 --mem 8 -- nice -n 19 ionice -c3)
export RUSTUP_TOOLCHAIN=1.93.1 UV_INDEX_URL=https://pypi.org/simple CARGO_BUILD_JOBS=4
step=$1; shift
case $step in
build)
  tag=$1; commit=$2
  [ -e "$tag" ] && { echo "$tag exists"; exit 1; }
  mkdir -p "$tag/src" logs
  git --git-dir="$HOME/Github/rang/.git" archive "$commit" | tar -x -C "$tag/src"
  echo "$commit" > "$tag/src/COMMIT"
  s=$(date +%s)
  "${B[@]}" bash -c "cd '$R/$tag/src' && python3 tools/wheel/build.py '$R/$tag/wheel'" > "logs/build-$tag.log" 2>&1 || { date -Is > "build-$tag.FAILED"; exit 1; }
  echo "build $tag $commit $(( $(date +%s) - s )) s" >> times.txt
  uv venv -q --python 3.12 "$tag/venv"
  w=$(ls "$R/$tag"/wheel/dist/*.whl)
  uv pip install -q --python "$tag/venv/bin/python" "$w" pyyaml python-casacore
  sha256sum "$w" >> wheel-hash.txt
  date -Is > "build-$tag.DONE" ;;
arm)
  name=$1; tag=$2; threads=$3; shift 3
  [ "${1:-}" = "--" ] && shift
  out=$R/bench/$name
  [ -e "$out" ] && { echo "$out exists"; exit 1; }
  mkdir -p bench
  s=$(date +%s)
  "${L[@]}" "$R/$tag/venv/bin/python" "$R/$tag/src/tools/dev_bench.py" dev-cal \
    --rang-core "$R/$tag/venv/bin/rang-core" --threads "$threads" --out "$out" "$@" \
    > "$out.out" 2>&1
  rc=$?
  echo "$(date -Is) arm $name build $tag threads $threads args $* rc $rc wall $(( $(date +%s) - s )) s" | tee -a times.txt
  date -Is > "bench/$name.DONE"
  exit $rc ;;
*) echo "unknown $step"; exit 2 ;;
esac
