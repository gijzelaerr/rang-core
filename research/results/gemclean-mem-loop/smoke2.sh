#!/bin/bash
# SPDX-License-Identifier: MIT
# dev-smoke, the fix or find-maxima arm against the recorded main arms. Usage: smoke2.sh LABEL WORKTREE
# The extension must be built first (checked: its git commit is the worktree's HEAD).
set -u
O=D:/rang/tmp/20261202-gemmem/smoke
W=$2; L=$1
for p in "" -fou; do
  x=(); [ -n "$p" ] && x=(--set 'image.extra_args=["-multiscale-fourier-resync"]')
  s=$(date +%s)
  $W/.venv/Scripts/python.exe $W/tools/dev_bench.py dev-smoke --fixtures D:/rang/tmp/20261130-run-speed/fixtures --d-cfg D:/rang/tmp/20261130-run-speed/Dcfg \
    --rang-core $W/.venv/Scripts/rang-core.exe --threads 16 --out $O/$L$p --expect $O/main$p/bench.json "${x[@]}" > $O/$L$p.out 2>&1
  echo "WALL $(( $(date +%s) - s )) $L$p rc=$?"
done
