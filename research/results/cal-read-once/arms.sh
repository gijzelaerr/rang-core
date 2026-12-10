#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #78 (cal-read-once): source trees, wheels and venvs of the arms on nash.
# arms.sh src ARM COMMIT [BARE-REPO] | build ARM | venv ARM (no deletes: fails if the target exists)
set -euo pipefail
R=$HOME/rang-data/outputs/20261210-cal-read-once
export RUSTUP_TOOLCHAIN=1.93.1 UV_INDEX_URL=https://pypi.org/simple CARGO_BUILD_JOBS=4
mkdir -p "$R/logs"; T=$R/build-times.tsv
[ -f "$T" ] || printf 'what\tseconds\trc\n' > "$T"
timed() { local name=$1; shift; local s e rc=0; s=$(date +%s.%N)
  "$@" > "$R/logs/$name.log" 2>&1 || rc=$?; e=$(date +%s.%N)
  printf '%s\t%.1f\t%s\n' "$name" "$(python3 -c "print($e - $s)")" "$rc" >> "$T"
  echo "$(date -Is) $name rc $rc"; return $rc; }
case $1 in
src)  # src ARM COMMIT [BUNDLE]: export COMMIT (from BUNDLE when given) into src-ARM
  S="$R/src-$2"; [ -e "$S" ] && { echo "$S exists"; exit 1; }; mkdir -p "$S"
  if [ -n "${4:-}" ]; then
    git --git-dir="$4" archive "$3" | tar -x -C "$S"
  else
    git -C ~/Github/rang fetch -q origin; git -C ~/Github/rang archive "$3" | tar -x -C "$S"
  fi
  echo "$3" > "$S/COMMIT" ;;
build) W="$R/wheels/$2"; [ -e "$W" ] && { echo "$W exists"; exit 1; }; mkdir -p "$R/wheels"
  timed "build-$2" bash -c "cd '$R/src-$2' && python3 tools/wheel/build.py '$W'" ;;
venv) V="$R/venv-$2"; [ -e "$V" ] && { echo "$V exists"; exit 1; }; uv venv -q --python 3.12 "$V"
  w=$(ls "$R"/wheels/$2/dist/*.whl)
  uv pip install -q --python "$V/bin/python" "$w" pyyaml
  echo "$2 $(sha256sum "$w")" >> "$R/wheel-hashes.txt" ;;
*) echo "unknown $1"; exit 2 ;;
esac
echo "done $*"
