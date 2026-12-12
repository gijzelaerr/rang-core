#!/bin/bash
# SPDX-License-Identifier: MIT
# fieldcache-ws-477 (issue #477) on nash: main against the branch, after
# research/results/fieldcache-views-454/nash.sh.
# Run root: ~/rang-data/outputs/20261212-fieldcache-ws-477 (removed after the
# measurement). Phases:
#   src <arm> <commit>            clone, fetch the branch, check out
#   build main                    release wheel into venv-main
#   overlay                       venv-branch: main's wheel, then the branch's
#                                 python/rang/*.py copied over the installed
#                                 package (the branch changes Python only)
#   bench <cfg> <arm>-<rep>..     tools/dev_bench.py dev-cal, hashes against
#                                 <cfg>'s main-1
#   time <cfg> <arm> <tag>        calibrate alone on a fresh dev-cal copy under
#                                 /usr/bin/time -v; tables and FLAG hashed
# <cfg>: `uniform` (the fixture's configuration, run D's `data.weights:
# uniform`: no weight column is read) or `as_is` (`data.weights: as_is`:
# WEIGHT_SPECTRUM is the weight column, the case of the issue).
# Each build and run takes the heavy lock (main checkout's copy, shared) at
# nice 19, ionice -c3. Fresh directories only: a phase fails if its output
# exists. The script deletes nothing: the MS copies of `time` are removed by
# hand, by exact path.
set -euo pipefail
R=$HOME/rang-data/outputs/20261212-fieldcache-ws-477
LOCK=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run)
NICE=(nice -n 19 ionice -c3)
export UV_INDEX_URL=https://pypi.org/simple
export UV_LINK_MODE=copy
el() { python3 -c "print(round($(date +%s.%N) - $1, 1))"; }
sets() {
  case $1 in
  uniform) ;;
  as_is) echo "--set data.weights=as_is" ;;
  *) echo "cfg $1?" >&2; exit 2 ;;
  esac
}
case $1 in
src)
  arm=$2; commit=$3
  [ ! -e "$R/src-$arm" ] || { echo "$R/src-$arm exists"; exit 1; }
  git clone -q https://github.com/gijzelaerr/rang-core.git "$R/src-$arm"
  git -C "$R/src-$arm" fetch -q origin fieldcache-ws-477 || true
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
  [ ! -e "$R/venv-branch" ] || { echo "$R/venv-branch exists"; exit 1; }
  uv venv -q --python 3.12 "$R/venv-branch"
  uv pip install -q --python "$R/venv-branch/bin/python" "$R"/wheel-main/*.whl pyyaml
  site=$("$R/venv-branch/bin/python" -c "import rang, os; print(os.path.dirname(rang.__file__))")
  cp --remove-destination "$R"/src-branch/python/rang/*.py "$site/"
  for arm in main branch; do
    s=$("$R/venv-$arm/bin/python" -c "import rang, os; print(os.path.dirname(rang.__file__))")
    (cd "$s" && sha256sum cal_gain.py cal_chain.py | sed "s/^/installed-$arm /")
    (cd "$R/src-$arm/python/rang" && sha256sum cal_gain.py cal_chain.py | sed "s/^/source-$arm /")
  done > "$R/overlay.sha"
  echo "OVERLAY $(git -C "$R/src-branch" rev-parse HEAD) into $site" ;;
bench)
  cfg=$2; shift 2
  mkdir -p "$R/bench/$cfg"
  for run in "$@"; do
    arm=${run%-*}
    out=$R/bench/$cfg/$run
    [ ! -e "$out" ] || { echo "$out exists"; exit 1; }
    expect=()
    [ "$run" != main-1 ] && expect=(--expect "$R/bench/$cfg/main-1/bench.json")
    echo "$(date -Is) start $cfg $run"
    # shellcheck disable=SC2046
    "${LOCK[@]}" --slots 10 --mem 24 -- "${NICE[@]}" \
      "$R/venv-main/bin/python" "$R/src-main/tools/dev_bench.py" dev-cal \
      --rang-core "$R/venv-$arm/bin/rang-core" --threads 8 --out "$out" $(sets "$cfg") \
      "${expect[@]}" > "$R/bench/$cfg/$run.out" 2>&1 || true
    echo "$(date -Is) end $cfg $run $(tail -1 "$R/bench/$cfg/$run.out")"
  done ;;
time)
  cfg=$2; arm=$3; tag=$4; d=$R/time/$cfg/$arm-$tag
  [ ! -e "$d" ] || { echo "$d exists"; exit 1; }
  mkdir -p "$d"
  src=$HOME/rang-data/dev-fixtures/dev-cal/dev-cal.ms
  yaml=$R/bench/$cfg/main-1/dev-cal.yaml
  cp -a "$src" "$d/dev-cal.ms"; chmod -R u+w "$d/dev-cal.ms"
  load=$(cut -d' ' -f1-3 /proc/loadavg)
  s=$(date +%s.%N); rc=0
  "${LOCK[@]}" --slots 10 --mem 24 -- "${NICE[@]}" env RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8 \
    /usr/bin/time -v -o "$d/time.txt" \
    "$R/venv-$arm/bin/rang-core" calibrate "$yaml" "$d/dev-cal.ms" --run-dir "$d/run" \
    > "$d/calibrate.log" 2>&1 || rc=$?
  wall=$(el "$s")
  python3 "$HOME/Github/rang/tools/heavy_lock.py" status > "$d/lock-after.txt" 2>&1 || true
  [ -f "$R/times.tsv" ] || printf 'cfg\tarm\ttag\twall_with_lock_wait_s\trc\tload_before\tdate\n' > "$R/times.tsv"
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$cfg" "$arm" "$tag" "$wall" "$rc" "$load" "$(date -Is)" >> "$R/times.tsv"
  (cd "$d/run/calibrate" && find . -type f ! -name '*.json' ! -name '*.log' ! -name table.lock -exec sha256sum {} + | sort -k2 > "$d/tables.sha")
  "$R/venv-main/bin/python" -c "
import hashlib, sys, numpy as np
from rang import core_ms
with core_ms.open_table(sys.argv[1]) as t:
    print(hashlib.sha256(np.ascontiguousarray(t.getcol('FLAG')).tobytes()).hexdigest())
" "$d/dev-cal.ms" > "$d/flag.sha" 2>&1
  echo "TIME $cfg $arm $tag wall(with lock wait) $wall rc $rc" ;;
*) echo "unknown $1"; exit 2 ;;
esac
