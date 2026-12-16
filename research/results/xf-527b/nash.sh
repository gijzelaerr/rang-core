#!/bin/bash
# SPDX-License-Identifier: MIT
# Issue #527 on visibilities (research/xf-527b.md), on nash. Run root R; the
# reporter's directory /home/oms/rang-527b is read only (copied, never written).
# Every job runs under the shared heavy lock at nice 19, ionice -c3.
#   src COMMIT   clone origin/main into R/src at COMMIT
#   build        rang wheel into R/venv-rang
#   casa         CASA 6.7.6.14 (public PyPI) into R/venv-casa
#   copy         the four blocks' MS and tables into R/in (cp, read-only source)
#   job NAME SLOTS MEM -- CMD...   one timed job: R/logs/NAME.{log,time}
set -euo pipefail
R=$HOME/rang-data/outputs/20261216-xf-527b
S=/home/oms/rang-527b
export RANG_HEAVY_LOCK=$HOME/rang-data/locks/heavy RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 RANG_HEAVY_NICE=19
export UV_INDEX_URL=https://pypi.org/simple UV_LINK_MODE=copy
LOCK=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run)
NICE=(nice -n 19 ionice -c3)
mkdir -p "$R/logs"
case $1 in
src)
  [ ! -e "$R/src" ] || { echo "$R/src exists"; exit 1; }
  git clone -q https://github.com/gijzelaerr/rang-core.git "$R/src"
  git -C "$R/src" checkout -q "$2"
  echo "SRC $(git -C "$R/src" rev-parse HEAD)" | tee "$R/logs/src.txt" ;;
build)
  for d in venv-rang wheel-rang; do [ ! -e "$R/$d" ] || { echo "$R/$d exists"; exit 1; }; done
  uv venv -q --python 3.12 "$R/venv-rang"
  (cd "$R/src" && CARGO_TARGET_DIR="$R/target" "${LOCK[@]}" --slots 8 --mem 16 -- \
     "${NICE[@]}" /usr/bin/time -v -o "$R/logs/build.time" uv tool run --from maturin==1.16.0 \
     maturin build --release --locked --out "$R/wheel-rang" --interpreter python3.12) > "$R/logs/build.log" 2>&1
  uv pip install -q --python "$R/venv-rang/bin/python" "$R"/wheel-rang/*.whl pyyaml python-casacore astropy scipy
  "$R/venv-rang/bin/python" -c 'import rang, rang._core; print("rang", rang.__version__)'
  uv pip freeze --python "$R/venv-rang/bin/python" > "$R/logs/venv-rang.freeze.txt" ;;
casa)
  [ ! -e "$R/venv-casa" ] || { echo "$R/venv-casa exists"; exit 1; }
  uv venv -q --python 3.12 "$R/venv-casa"
  uv pip install -q --python "$R/venv-casa/bin/python" -r "$R/src/tools/oracles/casa/requirements.lock" python-casacore
  site=$("$R/venv-casa/bin/python" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')
  printf '%s\n' 'measurespath = "/usr/share/casacore/data"' 'measures_auto_update = False' \
    'data_auto_update = False' 'nologfile = False' > "$site/casasiteconfig.py"
  "$R/venv-casa/bin/python" -c 'import casatasks, casatools; print("casatasks", casatasks.version_string(), "casatools", casatools.version_string())'
  uv pip freeze --python "$R/venv-casa/bin/python" > "$R/logs/venv-casa.freeze.txt" ;;
copy)
  [ ! -e "$R/in" ] || { echo "$R/in exists"; exit 1; }
  mkdir -p "$R/in"
  for b in 1674958555 1697172839 1698562253 1700804152; do
    mkdir -p "$R/in/$b"
    for ms in "$S/$b"/*.ms; do cp -r --no-preserve=ownership "$ms" "$R/in/$b/ms"; done
    if [ -d "$S/$b/tables" ]; then cp -r "$S/$b/tables" "$R/in/$b/tables"
    else mkdir -p "$R/in/$b/tables"; for t in K G B Gpol Df Kcross Xf; do cp -r "$S/$b/$t" "$R/in/$b/tables/$t"; done; fi
  done
  mkdir -p "$R/in/1696384274"; cp -r "$S/1696384274/caltables" "$R/in/1696384274/tables"
  chmod -R u+w "$R/in"
  du -sh "$R/in" | tee "$R/logs/copy.txt" ;;
job)
  name=$2; slots=$3; mem=$4; shift 5
  [ ! -e "$R/logs/$name.log" ] || { echo "$R/logs/$name.log exists"; exit 1; }
  cd "$R"
  rc=0
  "${LOCK[@]}" --slots "$slots" --mem "$mem" -- "${NICE[@]}" \
    /usr/bin/time -v -o "$R/logs/$name.time" "$@" > "$R/logs/$name.log" 2>&1 || rc=$?
  wall=$(awk -F': ' '/Elapsed/{print $2}' "$R/logs/$name.time")
  rss=$(awk -F': ' '/Maximum resident/{print $2}' "$R/logs/$name.time")
  printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$name" "$rc" "$wall" "$rss" "$slots" "$(date -Iseconds)" >> "$R/logs/runs.tsv"
  exit $rc ;;
esac
