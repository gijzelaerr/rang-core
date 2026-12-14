#!/bin/bash
# SPDX-License-Identifier: MIT
# Gate L-1 (#192), local oracle parity rows, on nash (research/l1-line-gate.md,
# research/results/l1-line-gate/README.md). Run root R below; a fresh clone of
# origin/main is built there, inputs are cut into R/in from the source MS (read
# only). Every job runs under the shared heavy lock at nice 19, ionice -c3.
# Phases fail if their output exists; the script deletes nothing.
#   src COMMIT      clone origin/main into R/src, check out COMMIT
#   build           rang wheel into R/venv-rang (+ python-casacore, astropy, scipy, pyyaml)
#   casa            CASA 6.7.6.14 (casatasks/casatools, public PyPI) into R/venv-casa,
#                   measures from Ubuntu's casacore-data, no auto-update
#   contsub         contsub (public PyPI) into R/venv-contsub
#   job NAME SLOTS MEM -- CMD...   one timed job: R/logs/NAME.{log,time}
set -euo pipefail
R=$HOME/rang-data/outputs/20261214-l1-oracle
export RANG_HEAVY_LOCK=$HOME/rang-data/locks/heavy RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 RANG_HEAVY_NICE=19
export UV_INDEX_URL=https://pypi.org/simple UV_LINK_MODE=copy
LOCK=(python3 "$R/src/tools/heavy_lock.py" run)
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
  uv pip freeze --python "$R/venv-casa/bin/python" > "$R/logs/venv-casa.freeze.txt"
  dpkg-query -W -f '${Package}=${Version}\n' casacore-data > "$R/logs/measures.txt" ;;
contsub)
  [ ! -e "$R/venv-contsub" ] || { echo "$R/venv-contsub exists"; exit 1; }
  uv venv -q --python 3.12 "$R/venv-contsub"
  uv pip install -q --python "$R/venv-contsub/bin/python" "contsub==${2:-1.0.5}" astropy
  uv pip freeze --python "$R/venv-contsub/bin/python" > "$R/logs/venv-contsub.freeze.txt" ;;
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
  echo "$name rc=$rc wall=$wall maxrss_kB=$rss"
  exit $rc ;;
*) echo "unknown phase $1" >&2; exit 2 ;;
esac
