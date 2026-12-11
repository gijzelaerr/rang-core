#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #484 (KCROSS and Xf on one thread at solint inf) on nash.
# Run root ~/rang-data/outputs/20261210-crosshand-par. Every build and run
# takes the heavy lock (main checkout's copy, shared 10 slots / 16 GB) at
# nice 19 / ionice -c3. A phase fails if its output exists.
#   run.sh build TAG REF          git archive REF (fetched from origin) to src-TAG,
#                                 wheel (tools/wheel/build.py), venv-TAG
#   run.sh probe TAG              probe.py at 1 and 10 threads (40,000 rows x
#                                 1,024 channels, 1 and 2 intervals)
#   run.sh arm TAG RUN [args...]  tools/dev_bench.py dev-cal --threads 8 into bench/RUN
set -uo pipefail
R=$HOME/rang-data/outputs/20261210-crosshand-par
cd "$R"
L=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 10 --mem 16 -- nice -n 19 ionice -c3)
export RUSTUP_TOOLCHAIN=1.93.1 UV_INDEX_URL=https://pypi.org/simple CARGO_BUILD_JOBS=10
step=$1; shift
case $step in
build)
  tag=$1; ref=$2
  [ -e "src-$tag" ] && { echo "src-$tag exists"; exit 1; }
  mkdir -p "src-$tag" logs
  git -C "$HOME/Github/rang" fetch -q origin
  git --git-dir="$HOME/Github/rang/.git" archive "$ref" | tar -x -C "src-$tag"
  git --git-dir="$HOME/Github/rang/.git" rev-parse "$ref" > "src-$tag/COMMIT"
  s=$(date +%s)
  "${L[@]}" bash -c "cd '$R/src-$tag' && python3 tools/wheel/build.py '$R/wheel-$tag'" > "logs/build-$tag.log" 2>&1 || { date -Is > "build-$tag.FAILED"; exit 1; }
  echo "$(date -Is) build $tag $(cat src-$tag/COMMIT) $(( $(date +%s) - s )) s" >> times.txt
  uv venv -q --python 3.12 "venv-$tag"
  w=$(ls "$R"/wheel-$tag/dist/*.whl)
  uv pip install -q --python "venv-$tag/bin/python" "$w" pyyaml
  sha256sum "$w" > "wheel-$tag.sha256"
  date -Is > "build-$tag.DONE" ;;
probe)
  tag=$1
  out=$R/probe-$tag.jsonl
  [ -e "$out" ] && { echo "$out exists"; exit 1; }
  for nt in 1 2; do for th in 1 10; do
    "${L[@]}" env RAYON_NUM_THREADS=$th "$R/venv-$tag/bin/python" "$R/probe.py" 40000 $nt 3 >> "$out" 2>> "logs/probe-$tag.err"
  done; done
  date -Is > "probe-$tag.DONE" ;;
arm)
  tag=$1; run=$2; shift 2
  out=$R/bench/$run
  [ -e "$out" ] && { echo "$out exists"; exit 1; }
  mkdir -p bench
  s=$(date +%s)
  "${L[@]}" "$R/venv-$tag/bin/python" "$R/src-$tag/tools/dev_bench.py" dev-cal \
    --rang-core "$R/venv-$tag/bin/rang-core" --threads 8 --out "$out" "$@" \
    > "$out.out" 2>&1
  rc=$?
  echo "$(date -Is) arm $tag $run args $* rc $rc wall $(( $(date +%s) - s )) s" | tee -a times.txt
  date -Is > "bench/$run.DONE"
  exit $rc ;;
*) echo "unknown $step"; exit 2 ;;
esac
