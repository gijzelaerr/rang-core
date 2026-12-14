#!/bin/bash
# SPDX-License-Identifier: MIT
# asec-521 (issue #521) on nash, after research/results/cal-hot-517/nash.sh.
# Run root: ~/rang-data/outputs/20261214-asec-521 (removed after the
# measurement). Inputs are the run root's own copies (in/).
#   inputs                  copy dev-cal.ms and D's cfg into in/
#   src <arm> <commit>      clone, fetch the branch, check out
#   build main              release wheel into venv-main
#   overlay [commit]        venv-branch: main's wheel, then the branch's
#                           python/rang/*.py over the installed package (the
#                           branch changes Python only)
#   cfg                     the dev-cal configuration (tools/dev_bench.py's)
#   time <arm> <tag> [prof] calibrate alone on a fresh dev-cal copy under
#                           /usr/bin/time -v; tables and FLAG hashed. `prof`:
#                           with prof521 timers (parent and
#                           child; not a timing run). ENV521="A=b C=d" adds
#                           environment variables to the run (the malloc arm)
#   bench <arm>-<rep>..     tools/dev_bench.py dev-cal, hashes against main-1
#   micro <arm> [args]      micro521.py
# Each build and run takes the heavy lock (main checkout's copy, shared) at
# nice 19, ionice -c3. Fresh directories only: a phase fails if its output
# exists. The script deletes nothing: the MS copies of `time` are removed by
# hand, by exact path.
set -euo pipefail
R=$HOME/rang-data/outputs/20261214-asec-521
LOCK=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run)
NICE=(nice -n 19 ionice -c3)
export UV_INDEX_URL=https://pypi.org/simple
export UV_LINK_MODE=copy
el() { python3 -c "print(round($(date +%s.%N) - $1, 1))"; }
case $1 in
inputs)
  [ ! -e "$R/in" ] || { echo "$R/in exists"; exit 1; }
  mkdir -p "$R/in/dev-cal"
  "${NICE[@]}" cp -a "$HOME/rang-data/dev-fixtures/dev-cal/." "$R/in/dev-cal/"
  "${NICE[@]}" cp -a "$HOME/rang-data/outputs/uhf-gate-20261126/D/cfg" "$R/in/cfg"
  du -sh "$R/in/dev-cal" "$R/in/cfg" ;;
src)
  arm=$2; commit=$3
  [ ! -e "$R/src-$arm" ] || { echo "$R/src-$arm exists"; exit 1; }
  git clone -q https://github.com/gijzelaerr/rang-core.git "$R/src-$arm"
  git -C "$R/src-$arm" fetch -q origin asec-521 || true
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
  uv pip install -q --python "$R/venv-$arm/bin/python" "$R"/wheel-$arm/*.whl pyyaml
  echo "BUILD $arm $(el "$s") s" ;;
overlay)
  # `overlay <commit>`: an existing venv-branch moves to that commit.
  if [ -n "${2:-}" ]; then
    git -C "$R/src-branch" fetch -q origin asec-521
    git -C "$R/src-branch" checkout -q "$2"
  else
    [ ! -e "$R/venv-branch" ] || { echo "$R/venv-branch exists"; exit 1; }
    uv venv -q --python 3.12 "$R/venv-branch"
    uv pip install -q --python "$R/venv-branch/bin/python" "$R"/wheel-main/*.whl pyyaml
  fi
  site=$("$R/venv-branch/bin/python" -c "import rang, os; print(os.path.dirname(rang.__file__))")
  cp --remove-destination "$R"/src-branch/python/rang/*.py "$site/"
  for arm in main branch; do
    s=$("$R/venv-$arm/bin/python" -c "import rang, os; print(os.path.dirname(rang.__file__))")
    (cd "$s" && sha256sum cal_chain.py applycal.py core_flag.py cal_gain.py | sed "s/^/installed-$arm /")
    (cd "$R/src-$arm/python/rang" && sha256sum cal_chain.py applycal.py core_flag.py cal_gain.py | sed "s/^/source-$arm /")
  done > "$R/overlay.sha"
  (cd "$R/src-branch" && git diff --stat "$(git -C "$R/src-main" rev-parse HEAD)" HEAD -- core src Cargo.toml Cargo.lock) >> "$R/overlay.sha"
  echo "OVERLAY $(git -C "$R/src-branch" rev-parse HEAD) into $site" ;;
cfg)
  mkdir -p "$R/cfg"
  (cd "$R/src-main/tools" && "$R/venv-main/bin/python" -c "
import sys
from pathlib import Path
import dev_bench
print(dev_bench.configure('dev-cal', Path(sys.argv[2]), Path(sys.argv[1]))[0])
" "$R/cfg" "$R/in/cfg") ;;
time)
  arm=$2; tag=$3; prof=${4:-}; d=$R/time/$arm-$tag
  [ ! -e "$d" ] || { echo "$d exists"; exit 1; }
  mkdir -p "$d"
  src=$R/in/dev-cal/dev-cal.ms
  yaml=$R/cfg/dev-cal.yaml
  "${NICE[@]}" cp -a "$src" "$d/dev-cal.ms"; chmod -R u+w "$d/dev-cal.ms"
  extra=()
  # prof521/sitecustomize.py installs the timers in the parent and in the
  # spawned child (Gsec, Asec, F).
  [ -z "$prof" ] || extra=("PROF517_OUT=$d/prof" "PYTHONPATH=$R/prof521")
  # shellcheck disable=SC2206
  [ -z "${ENV521:-}" ] || extra+=($ENV521)
  load=$(cut -d' ' -f1-3 /proc/loadavg)
  s=$(date +%s.%N); rc=0
  "${LOCK[@]}" --slots 10 --mem 24 -- "${NICE[@]}" env RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8 \
    "${extra[@]}" /usr/bin/time -v -o "$d/time.txt" \
    "$R/venv-$arm/bin/rang-core" calibrate "$yaml" "$d/dev-cal.ms" --run-dir "$d/run" \
    > "$d/calibrate.log" 2>&1 || rc=$?
  wall=$(el "$s")
  python3 "$HOME/Github/rang/tools/heavy_lock.py" status > "$d/lock-after.txt" 2>&1 || true
  [ -f "$R/times.tsv" ] || printf 'arm\ttag\twall_with_lock_wait_s\trc\tload_before\tdate\n' > "$R/times.tsv"
  printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$arm" "$tag" "$wall" "$rc" "$load" "$(date -Is)" >> "$R/times.tsv"
  (cd "$d/run/calibrate" && "${NICE[@]}" find . -type f ! -name '*.json' ! -name '*.log' ! -name table.lock -exec sha256sum {} + | sort -k2 > "$d/tables.sha")
  # FLAG as cal-hot-517 hashed it, then every column of the main table
  # (name, type, shape, sha256 of its cells in row order) and the MS's files.
  "${LOCK[@]}" --slots 2 --mem 8 -- "${NICE[@]}" \
    "$R/venv-main/bin/python" "$R/mscols.py" "$d/dev-cal.ms" "$d/flag.sha" > "$d/ms.sha" 2>&1
  (cd "$d/dev-cal.ms" && find . -type f | sort > "$d/ms.files")
  echo "TIME $arm $tag wall(with lock wait) $wall rc $rc" ;;
bench)
  shift
  mkdir -p "$R/bench"
  for run in "$@"; do
    arm=${run%-*}
    out=$R/bench/$run
    [ ! -e "$out" ] || { echo "$out exists"; exit 1; }
    expect=()
    [ "$run" != main-1 ] && expect=(--expect "$R/bench/main-1/bench.json")
    echo "$(date -Is) start $run"
    "${LOCK[@]}" --slots 10 --mem 24 -- "${NICE[@]}" \
      "$R/venv-main/bin/python" "$R/src-main/tools/dev_bench.py" dev-cal \
      --fixtures "$R/in" --d-cfg "$R/in/cfg" \
      --rang-core "$R/venv-$arm/bin/rang-core" --threads 8 --out "$out" \
      "${expect[@]}" > "$R/bench/$run.out" 2>&1 || true
    echo "$(date -Is) end $run $(tail -1 "$R/bench/$run.out")"
  done ;;
micro)
  arm=$2
  "${LOCK[@]}" --slots 8 --mem 16 -- "${NICE[@]}" env RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8 \
    "$R/venv-$arm/bin/python" "$R/micro521.py" "${@:3}" ;;
*) echo "unknown $1"; exit 2 ;;
esac
