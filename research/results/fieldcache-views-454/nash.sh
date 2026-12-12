#!/bin/bash
# SPDX-License-Identifier: MIT
# fieldcache-views-454 (issue #454) on nash: main against the branch.
# Run root: ~/rang-data/outputs/20261211-fieldcache-views-454 (removed after
# the measurement). Phases:
#   src <arm> <commit> [bundle]   clone, then check out (branch from a bundle)
#   build main                    release wheel into venv-main
#   overlay                       venv-branch: main's wheel, then the branch's
#                                 python/rang/*.py copied over the installed
#                                 package (the branch changes Python only)
#   prof <arm> <tag>              calibrate on a dev-cal copy with every field
#                                 cache read logged (gatherlog.py); counts only
#   bench <fixture> <arm>-<rep>.. tools/dev_bench.py, hashes against main-1
#   time <arm> <tag>              calibrate alone on a fresh dev-cal copy under
#                                 /usr/bin/time -v; tables and FLAG hashed
# Each build and run takes the heavy lock (main checkout's copy) at nice 19,
# ionice -c3. Fresh directories only: a phase fails if its output exists.
set -euo pipefail
R=$HOME/rang-data/outputs/20261211-fieldcache-views-454
LOCK=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run)
NICE=(nice -n 19 ionice -c3)
export UV_INDEX_URL=https://pypi.org/simple
# Copies, not hard links into uv's cache: `overlay` writes into the installed
# package (a hard link once made it write into the cache and venv-main).
export UV_LINK_MODE=copy
el() { python3 -c "print(round($(date +%s.%N) - $1, 1))"; }
case $1 in
src)
  arm=$2; commit=$3; bundle=${4:-}
  [ ! -e "$R/src-$arm" ] || { echo "$R/src-$arm exists"; exit 1; }
  git clone -q https://github.com/gijzelaerr/rang-core.git "$R/src-$arm"
  [ -z "$bundle" ] || git -C "$R/src-$arm" fetch -q "$R/$bundle" fieldcache-views-454
  git -C "$R/src-$arm" checkout -q "$commit"
  echo "SRC $arm $(git -C "$R/src-$arm" rev-parse HEAD)" ;;
venv)  # venv <arm>: a venv from the arm's existing wheel
  arm=$2; [ ! -e "$R/venv-$arm" ] || { echo "$R/venv-$arm exists"; exit 1; }
  uv venv -q --python 3.12 "$R/venv-$arm"
  uv pip install -q --python "$R/venv-$arm/bin/python" "$R"/wheel-$arm/*.whl pyyaml
  echo "VENV $arm" ;;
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
  [ ! -e "$R/venv-branch" ] || { echo "$R/venv-branch exists"; exit 1; }
  uv venv -q --python 3.12 "$R/venv-branch"
  uv pip install -q --python "$R/venv-branch/bin/python" "$R"/wheel-main/*.whl pyyaml
  site=$("$R/venv-branch/bin/python" -c "import rang, os; print(os.path.dirname(rang.__file__))")
  cp --remove-destination "$R"/src-branch/python/rang/*.py "$site/"
  (cd "$site" && sha256sum core_fieldcache.py) > "$R/overlay.sha"
  echo "OVERLAY $(git -C "$R/src-branch" rev-parse HEAD) into $site" ;;
prof)
  arm=$2; tag=$3; d=$R/prof/$arm-$tag
  [ ! -e "$d" ] || { echo "$d exists"; exit 1; }
  mkdir -p "$d"
  src=$HOME/rang-data/dev-fixtures/dev-cal/dev-cal.ms
  cp -a "$src" "$d/dev-cal.ms"; chmod -R u+w "$d/dev-cal.ms"
  cfg=$R/bench/dev-cal/main-1/dev-cal.yaml
  s=$(date +%s.%N); rc=0
  "${LOCK[@]}" --slots 10 --mem 24 -- "${NICE[@]}" env RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8 \
    GATHERLOG_DIR="$d/log" "$R/venv-$arm/bin/python" "$R/gatherlog.py" \
    calibrate "$cfg" "$d/dev-cal.ms" --run-dir "$d/run" > "$d/calibrate.log" 2>&1 || rc=$?
  echo "PROF $arm $tag rc $rc $(el "$s") s"
  case "$d/dev-cal.ms" in "$R"/prof/*/dev-cal.ms) rm -r -- "$d/dev-cal.ms" ;; esac ;;
bench)
  fx=$2; shift 2
  mkdir -p "$R/bench/$fx"
  for run in "$@"; do
    arm=${run%-*}
    out=$R/bench/$fx/$run
    [ ! -e "$out" ] || { echo "$out exists"; exit 1; }
    expect=()
    [ "$run" != main-1 ] && expect=(--expect "$R/bench/$fx/main-1/bench.json")
    echo "$(date -Is) start $fx $run"
    "${LOCK[@]}" --slots 10 --mem 24 -- "${NICE[@]}" \
      "$R/venv-main/bin/python" "$R/src-branch/tools/dev_bench.py" "$fx" \
      --rang-core "$R/venv-$arm/bin/rang-core" --threads 8 --out "$out" "${expect[@]}" \
      > "$R/bench/$fx/$run.out" 2>&1 || true
    echo "$(date -Is) end $fx $run $(tail -1 "$R/bench/$fx/$run.out")"
  done ;;
time)
  arm=$2; tag=$3; d=$R/time/$arm-$tag
  [ ! -e "$d" ] || { echo "$d exists"; exit 1; }
  mkdir -p "$d"
  src=$HOME/rang-data/dev-fixtures/dev-cal/dev-cal.ms
  cfg=$R/bench/dev-cal/main-1/dev-cal.yaml
  cp -a "$src" "$d/dev-cal.ms"; chmod -R u+w "$d/dev-cal.ms"
  load=$(cut -d' ' -f1-3 /proc/loadavg)
  s=$(date +%s.%N); rc=0
  "${LOCK[@]}" --slots 10 --mem 24 -- "${NICE[@]}" env RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8 \
    /usr/bin/time -v -o "$d/time.txt" \
    "$R/venv-$arm/bin/rang-core" calibrate "$cfg" "$d/dev-cal.ms" --run-dir "$d/run" \
    > "$d/calibrate.log" 2>&1 || rc=$?
  wall=$(el "$s")
  u=$(grep "User time" "$d/time.txt" | awk '{print $NF}')
  sy=$(grep "System time" "$d/time.txt" | awk '{print $NF}')
  rss=$(grep "Maximum resident" "$d/time.txt" | awk '{print $NF}')
  [ -f "$R/times.tsv" ] || printf 'arm\ttag\twall_s\tuser_s\tsys_s\tmaxrss_kb\trc\tload_before\tdate\n' > "$R/times.tsv"
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$arm" "$tag" "$wall" "$u" "$sy" "$rss" "$rc" "$load" "$(date -Is)" >> "$R/times.tsv"
  (cd "$d/run/calibrate" && find . -type f ! -name '*.json' ! -name '*.log' ! -name table.lock -exec sha256sum {} + | sort -k2 > "$d/tables.sha")
  "$R/venv-main/bin/python" -c "
import hashlib, sys, numpy as np
from rang import core_ms
with core_ms.open_table(sys.argv[1]) as t:
    print(hashlib.sha256(np.ascontiguousarray(t.getcol('FLAG')).tobytes()).hexdigest())
" "$d/dev-cal.ms" > "$d/flag.sha" 2>&1
  case "$d/dev-cal.ms" in "$R"/time/*/dev-cal.ms) rm -r -- "$d/dev-cal.ms" ;; esac
  echo "TIME $arm $tag wall $wall rc $rc" ;;
*) echo "unknown $1"; exit 2 ;;
esac
