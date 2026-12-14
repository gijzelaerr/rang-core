#!/bin/bash
# SPDX-License-Identifier: MIT
# malloc-523 (issue #523) on nash, after research/results/asec-521/nash.sh.
# Run root: ~/rang-data/outputs/20261214-malloc-523. Inputs are the run
# root's own copies (in/), their manifests pointed at those copies.
#   inputs                 copy dev-cal, dev-smoke and D's cfg into in/
#   src <arm> <commit>     clone, fetch the branch, check out
#   build main             release wheel into venv-main
#   overlay [commit]       venv-branch: main's wheel, then the branch's
#                          python/rang/*.py over the installed package (the
#                          branch changes Python only)
#   bins                   bin-<arm>/rang-core: treerss.py around the venv's
#                          rang-core (peak RSS of the stage's process tree,
#                          parent and spawned children summed), bin-<arm>/python
#   bench <fixture> <arm>-<tag>..
#                          tools/dev_bench.py (main's copy), hashes against
#                          <fixture>/main-1. Arms: main, branch, env (main's
#                          build with glibc's malloc variables in the
#                          environment of every stage process). SETS="k=v .."
#                          adds dev_bench --set options and SUB a suffix to
#                          the fixture's result directory (dev-cal-lim3);
#                          STAGES="run" runs `rang-core run` (one process)
# Each build and run takes the heavy lock (shared) at nice 19, ionice -c3.
# Fresh directories only: a phase fails if its output exists. The script
# deletes nothing (dev_bench removes its own MS copies).
set -euo pipefail
R=$HOME/rang-data/outputs/20261214-malloc-523
LOCK=(python3 "$R/src-main/tools/heavy_lock.py" run)
NICE=(nice -n 19 ionice -c3)
MALLOC_ENV=(MALLOC_MMAP_MAX_=0 MALLOC_TRIM_THRESHOLD_=68719476736
  GLIBC_TUNABLES=glibc.malloc.mmap_max=0:glibc.malloc.trim_threshold=68719476736)
export UV_INDEX_URL=https://pypi.org/simple
export UV_LINK_MODE=copy
el() { python3 -c "print(round($(date +%s.%N) - $1, 1))"; }
case $1 in
inputs)
  [ ! -e "$R/in" ] || { echo "$R/in exists"; exit 1; }
  mkdir -p "$R/in"
  for f in dev-cal dev-smoke; do
    "${NICE[@]}" cp -a "$HOME/rang-data/dev-fixtures/$f" "$R/in/$f"
    chmod u+w "$R/in/$f/manifest.json"
    python3 - "$R/in/$f/manifest.json" "$R/in/$f/$f.ms" <<'PY'
import json, sys
p, ms = sys.argv[1], sys.argv[2]
m = json.load(open(p))
m["ms"] = ms
json.dump(m, open(p, "w"), indent=1)
PY
  done
  "${NICE[@]}" cp -a "$HOME/rang-data/outputs/uhf-gate-20261126/D/cfg" "$R/in/cfg"
  du -sh "$R"/in/* ;;
src)
  arm=$2; commit=$3
  [ ! -e "$R/src-$arm" ] || { echo "$R/src-$arm exists"; exit 1; }
  git clone -q https://github.com/gijzelaerr/rang-core.git "$R/src-$arm"
  git -C "$R/src-$arm" fetch -q origin malloc-523 || true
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
  if [ -n "${2:-}" ]; then
    git -C "$R/src-branch" fetch -q origin malloc-523
    git -C "$R/src-branch" checkout -q "$2"
  else
    [ ! -e "$R/venv-branch" ] || { echo "$R/venv-branch exists"; exit 1; }
    uv venv -q --python 3.12 "$R/venv-branch"
    uv pip install -q --python "$R/venv-branch/bin/python" "$R"/wheel-main/*.whl pyyaml
  fi
  site=$("$R/venv-branch/bin/python" -c "import rang, os; print(os.path.dirname(rang.__file__))")
  cp --remove-destination "$R"/src-branch/python/rang/*.py "$site/"
  (cd "$site" && sha256sum core_malloc.py core_pipeline.py cal_chain.py core.py | sed "s/^/installed-branch /") > "$R/overlay.sha"
  (cd "$R/src-branch/python/rang" && sha256sum core_malloc.py core_pipeline.py cal_chain.py core.py | sed "s/^/source-branch /") >> "$R/overlay.sha"
  (cd "$R/src-branch" && git diff --stat "$(git -C "$R/src-main" rev-parse HEAD)" HEAD -- core src Cargo.toml Cargo.lock) >> "$R/overlay.sha"
  echo "OVERLAY $(git -C "$R/src-branch" rev-parse HEAD) into $site" ;;
bins)
  for arm in main branch; do
    b=$R/bin-$arm
    [ ! -e "$b" ] || { echo "$b exists"; exit 1; }
    mkdir -p "$b"
    # a script, not a symlink: a symlinked venv python finds no pyvenv.cfg
    printf '#!/bin/bash\nexec %s "$@"\n' "$R/venv-$arm/bin/python" > "$b/python"
    chmod +x "$b/python"
    printf '#!/bin/bash\nexec %s %s %s "$@"\n' "$R/venv-$arm/bin/python" \
      "$R/treerss.py" "$R/venv-$arm/bin/rang-core" > "$b/rang-core"
    chmod +x "$b/rang-core"
  done ;;
bench)
  fixture=$2; shift 2
  res=$fixture${SUB:-}
  mkdir -p "$R/bench/$res"
  sets=()
  for kv in ${SETS:-}; do sets+=(--set "$kv"); done
  [ -z "${STAGES:-}" ] || sets+=(--stages $STAGES)
  for run in "$@"; do
    arm=${run%-*}
    out=$R/bench/$res/$run
    [ ! -e "$out" ] || { echo "$out exists"; exit 1; }
    expect=()
    [ "$run" != main-1 ] && expect=(--expect "$R/bench/$res/main-1/bench.json")
    bin=$R/bin-$arm; extra=()
    if [ "$arm" = env ]; then bin=$R/bin-main; extra=("${MALLOC_ENV[@]}"); fi
    mkdir -p "$out.rss"
    load=$(cut -d' ' -f1-3 /proc/loadavg)
    echo "$(date -Is) start $fixture $run load $load"
    "${LOCK[@]}" --slots 10 --mem 24 -- "${NICE[@]}" env TREERSS_DIR="$out.rss" "${extra[@]}" \
      "$R/venv-main/bin/python" "$R/src-main/tools/dev_bench.py" "$fixture" \
      --fixtures "$R/in" --d-cfg "$R/in/cfg" \
      --rang-core "$bin/rang-core" --threads 8 --out "$out" \
      "${sets[@]}" "${expect[@]}" > "$out.out" 2>&1 || true
    # the stage directories' files (`rang-core run` leaves them unhashed)
    (cd "$out/run" && find . -type f ! -name '*.json' ! -name '*.log' ! -name table.lock \
       ! -path './receipts/*' -exec sha256sum {} + | sort -k2 > "$out.run.sha") || true
    echo "$(date -Is) end $res $run $(tail -1 "$out.out")"
  done ;;
*) echo "unknown $1"; exit 2 ;;
esac
