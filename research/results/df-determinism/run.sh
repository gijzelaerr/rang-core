#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Does main's calibrate output on dev-cal depend on threads or the memory
# limit? Builds main's wheel once, then runs the arms, each its own heavy-lock
# hold (shared, 10 slots, 16 GB) at nice 19 / ionice -c3.
# run.sh build COMMIT | run.sh arm TAG THREADS [ENV=VAL...] [-- dev_bench args...]
set -uo pipefail
R=$HOME/rang-data/outputs/20261210-df-determinism
cd "$R"
L=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 10 --mem 16 -- nice -n 19 ionice -c3)
B=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 4 --mem 8 -- nice -n 19 ionice -c3)
export RUSTUP_TOOLCHAIN=1.93.1 UV_INDEX_URL=https://pypi.org/simple CARGO_BUILD_JOBS=4
step=$1; shift
case $step in
build)
  [ -e src ] && { echo "src exists"; exit 1; }
  mkdir -p src logs
  git --git-dir="$HOME/Github/rang/.git" archive "$1" | tar -x -C src
  echo "$1" > src/COMMIT
  s=$(date +%s)
  "${B[@]}" bash -c "cd '$R/src' && python3 tools/wheel/build.py '$R/wheel'" > logs/build.log 2>&1 || { date -Is > build.FAILED; exit 1; }
  echo "build $(( $(date +%s) - s )) s" >> times.txt
  uv venv -q --python 3.12 venv
  w=$(ls "$R"/wheel/dist/*.whl)
  uv pip install -q --python venv/bin/python "$w" pyyaml
  sha256sum "$w" > wheel-hash.txt
  date -Is > build.DONE ;;
arm)
  tag=$1; threads=$2; shift 2
  envs=()
  while [ $# -gt 0 ] && [ "$1" != "--" ]; do envs+=("$1"); shift; done
  [ "${1:-}" = "--" ] && shift
  out=$R/bench/$tag
  [ -e "$out" ] && { echo "$out exists"; exit 1; }
  mkdir -p bench
  s=$(date +%s)
  "${L[@]}" env "${envs[@]}" "$R/venv/bin/python" "$R/src/tools/dev_bench.py" dev-cal \
    --rang-core "$R/venv/bin/rang-core" --threads "$threads" --out "$out" "$@" \
    > "$out.out" 2>&1
  rc=$?
  echo "$(date -Is) arm $tag threads $threads env ${envs[*]} args $* rc $rc wall $(( $(date +%s) - s )) s" | tee -a times.txt
  date -Is > "bench/$tag.DONE"
  exit $rc ;;
*) echo "unknown $step"; exit 2 ;;
esac
