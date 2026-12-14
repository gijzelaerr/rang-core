#!/bin/bash
# SPDX-License-Identifier: MIT
# apply-terms-516 (issue #516) on nash, after research/results/asec-521/nash.sh.
# Run root: ~/rang-data/outputs/20261214-apply-terms-516 (removed after the
# measurement). Inputs are the run root's own copies (in/).
#   inputs                  copy dev-cal.ms and D's cfg into in/
#   src <arm> <commit>      clone (main from GitHub; the branch's commit from
#                           the bundle in the run root), check out
#   build <arm>             release wheel into venv-<arm> (the branch changes
#                           Rust: both arms are built from source)
#   cfg                     the dev-cal configuration (tools/dev_bench.py's)
#   time <arm> <tag>        calibrate alone on a fresh dev-cal copy under
#                           /usr/bin/time -v; tables, FLAG and every column hashed
#   bench <arm>-<rep>..     tools/dev_bench.py dev-cal, hashes against main-1
#   micro <arm> args        b476.py (the cal_apply kernel alone)
# Each build and run takes the heavy lock (main checkout's copy, shared) at
# nice 19, ionice -c3. Fresh directories only: a phase fails if its output
# exists. The script deletes nothing: MS copies are removed by exact path.
set -euo pipefail
R=$HOME/rang-data/outputs/20261214-apply-terms-516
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
  [ ! -f "$R/branch.bundle" ] || git -C "$R/src-$arm" fetch -q "$R/branch.bundle" apply-terms-516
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
cfg)
  mkdir -p "$R/cfg"
  (cd "$R/src-main/tools" && "$R/venv-main/bin/python" -c "
import sys
from pathlib import Path
import dev_bench
print(dev_bench.configure('dev-cal', Path(sys.argv[2]), Path(sys.argv[1]))[0])
" "$R/cfg" "$R/in/cfg") ;;
time)
  arm=$2; tag=$3; d=$R/time/$arm-$tag
  [ ! -e "$d" ] || { echo "$d exists"; exit 1; }
  mkdir -p "$d"
  "${NICE[@]}" cp -a "$R/in/dev-cal/dev-cal.ms" "$d/dev-cal.ms"; chmod -R u+w "$d/dev-cal.ms"
  load=$(cut -d' ' -f1-3 /proc/loadavg)
  s=$(date +%s.%N); rc=0
  "${LOCK[@]}" --slots 10 --mem 24 -- "${NICE[@]}" env RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8 \
    /usr/bin/time -v -o "$d/time.txt" \
    "$R/venv-$arm/bin/rang-core" calibrate "$R/cfg/dev-cal.yaml" "$d/dev-cal.ms" --run-dir "$d/run" \
    > "$d/calibrate.log" 2>&1 || rc=$?
  wall=$(el "$s")
  python3 "$HOME/Github/rang/tools/heavy_lock.py" status > "$d/lock-after.txt" 2>&1 || true
  [ -f "$R/times.tsv" ] || printf 'arm\ttag\twall_with_lock_wait_s\trc\tload_before\tdate\n' > "$R/times.tsv"
  printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$arm" "$tag" "$wall" "$rc" "$load" "$(date -Is)" >> "$R/times.tsv"
  (cd "$d/run/calibrate" && "${NICE[@]}" find . -type f ! -name '*.json' ! -name '*.log' ! -name table.lock -exec sha256sum {} + | sort -k2 > "$d/tables.sha")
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
  "${LOCK[@]}" --slots 4 --mem 16 -- "${NICE[@]}" env RAYON_NUM_THREADS=4 \
    "$R/venv-$arm/bin/python" "$R/b476.py" "${@:3}" ;;
*) echo "unknown $1"; exit 2 ;;
esac
