#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #82 step 1: one dev_bench run of FIXTURE with ARM's build, CPU and RSS
# sampled each second (sample.py), per-term table by sections.py.
# prof.sh FIXTURE ARM TAG [dev_bench args...]
set -uo pipefail
R=$HOME/rang-data/outputs/20261210-cal-concurrent
fx=$1; arm=$2; tag=$3; shift 3; out=$R/prof/$fx-$arm-$tag
[ -e "$out" ] && { echo "$out exists"; exit 1; }
mkdir -p "$R/prof"
( sleep 1; timeout 4h python3 "$R/sample.py" "$out" ) &
sp=$!
"$R/venv-$arm/bin/python" "$R/src-$arm/tools/dev_bench.py" "$fx" \
  --rang-core "$R/venv-$arm/bin/rang-core" --threads 8 --out "$out" "$@" \
  > "$R/prof/$fx-$arm-$tag.out" 2>&1
rc=$?
wait $sp
python3 "$R/sections.py" "$out" > "$out/sections.tsv" 2>&1
echo "$(date -Is) prof $fx $arm $tag rc $rc" | tee -a "$R/prof/DONE.log"
