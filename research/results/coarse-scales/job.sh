#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# job.sh BIN BASE LOG: the arms of research/coarse-scales.md section 3a on H4, natively on Windows
# (Git Bash), back to back, each under the main checkout's tools/heavy_lock.py (shared, 8 slots).
# BIN is the branch's gemclean, BASE the binary of origin/main: the controls run with both, for
# the byte identity of the run without the flag (compare.sh).
set -u
bin=$1; base=$2; log=$3
here=$(dirname "$(readlink -f "$0")")
PY=$(cygpath -w /c/Users/gijsm/Github/rang/.venv/Scripts/python.exe)
LOCK=$(cygpath -w /c/Users/gijsm/Github/rang/tools/heavy_lock.py)
ARMS=$(cygpath -w "$here/arms.py")
echo "START $(date -Is)" >"$log"
for set in P D A; do
  "$PY" "$LOCK" run --slots 8 --mem 8 -- "$PY" "$ARMS" "$base" "$set-c" --base >>"$log" 2>&1
  for lattice in c 13 6; do
    "$PY" "$LOCK" run --slots 8 --mem 8 -- "$PY" "$ARMS" "$bin" "$set-$lattice" >>"$log" 2>&1
  done
done
echo "END $(date -Is)" >>"$log"
