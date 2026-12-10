#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #445: dev_bench identity runs. bench.sh FIXTURE ARM [EXPECT_ARM]
set -uo pipefail
B=$HOME/Build/tmp/20261209-cal-layout
R=$HOME/rang-data/outputs/20261209-cal-layout/bench
mkdir -p "$R"; out=$R/$1-$2; rm -rf "$out"
exp=(); [ -n "${3:-}" ] && exp=(--expect "$R/$1-$3/bench.json")
echo "$(date -Is) start $1 $2"
"$B/venv-thin/bin/python" "$B/src-main/tools/dev_bench.py" "$1" --rang-core "$B/venv-$2/bin/rang-core" \
  --threads 8 --out "$out" "${exp[@]}" > "$R/$1-$2.out" 2>&1
echo "$(date -Is) end $1 $2 rc $? $(tail -1 "$R/$1-$2.out")"
