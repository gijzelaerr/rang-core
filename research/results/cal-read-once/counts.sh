#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #78: count the MS reads of each field per calibrate step (readlog.py),
# field cache on (main as merged) and off (RANG_FIELD_CACHE=0), dev-smoke
# (flag, calibrate) and dev-cal (calibrate). Counts only; timings: time.sh.
# counts.sh FIXTURE ARM MODE(on|off) [EXPECT-RUN]
set -uo pipefail
R=$HOME/rang-data/outputs/20261210-cal-read-once
fx=$1; arm=$2; mode=$3; name=count-$fx-$arm-$mode
out=$R/bench/$name
[ -e "$out" ] && { echo "$out exists"; exit 1; }
mkdir -p "$R/bench" "$R/fields"
V=$R/venv-$arm
F=$R/fields/$fx.npy
[ -f "$F" ] || "$V/bin/python" "$R/readsum.py" fields "$HOME/rang-data/dev-fixtures/$fx/$fx.ms" "$F"
W=$R/bench/$name.rang-core
printf '#!/bin/bash\nexec env READLOG_DIR=%q READLOG_FIELDS=%q %q %q "$@"\n' \
  "$R/bench/$name.reads" "$F" "$V/bin/python" "$R/readlog.py" > "$W"
chmod +x "$W"
stages=(calibrate); [ "$fx" = dev-smoke ] && stages=(flag calibrate)
exp=(); [ -n "${4:-}" ] && exp=(--expect "$R/bench/$4/bench.json")
envs=(); [ "$mode" = off ] && envs=(RANG_FIELD_CACHE=0)
echo "$(date -Is) start $name load $(cut -d' ' -f1-3 /proc/loadavg)"
env "${envs[@]}" "$V/bin/python" "$R/src-$arm/tools/dev_bench.py" "$fx" --rang-core "$W" \
  --threads 8 --stages "${stages[@]}" --out "$out" "${exp[@]}" > "$R/bench/$name.out" 2>&1
rc=$?
"$V/bin/python" "$R/readsum.py" sum "$R/bench/$name.reads" > "$R/bench/$name.sum.txt" 2>&1
echo "$(date -Is) end $name rc $rc $(tail -1 "$R/bench/$name.out")"
