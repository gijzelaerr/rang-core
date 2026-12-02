#!/bin/bash
# conv-channel-parallel: dev-smoke, main against branch, under one exclusive heavy_lock hold
# (research/conv-channel-parallel.md). Fixture copy and D's cfg on glacier from run-speed.
set -u
SCR=D:/rang/tmp/20261202-convpar/smoke
FIX=D:/rang/tmp/20261130-run-speed/fixtures
DCFG=D:/rang/tmp/20261130-run-speed/Dcfg
BENCH=C:/Users/gijsm/Worktrees/rang/conv-channel-parallel/tools/dev_bench.py
mkdir -p $SCR
# The branch's extension at the branch's head (built inside the hold, not timed).
( cd C:/Users/gijsm/Worktrees/rang/conv-channel-parallel &&   C:/Users/gijsm/Worktrees/rang/conv-channel-parallel/.venv/Scripts/maturin.exe develop --release --offline )   > $SCR-maturin.log 2>&1 || { echo "maturin failed"; exit 1; }
arm() { # $1 label $2 worktree $3 expect-label (or empty) $4.. extra args
  local wt=C:/Users/gijsm/Worktrees/rang/$2 label=$1 exp=$3; shift 3
  local s=$(date +%s.%N)
  $wt/.venv/Scripts/python.exe $BENCH dev-smoke --fixtures $FIX --d-cfg $DCFG \
    --rang-core $wt/.venv/Scripts/rang-core.exe --threads 16 --out $SCR/$label \
    ${exp:+--expect $SCR/$exp/bench.json} "$@" > $SCR/$label.out 2>&1
  local rc=$?
  echo "WALL $(awk "BEGIN{print $(date +%s.%N) - $s}") $label rc=$rc"
}
FOU='image.extra_args=["-multiscale-fourier-resync"]'
arm main-1 convpar-base ""
arm branch-1 conv-channel-parallel main-1
arm main-2 convpar-base main-1
arm branch-2 conv-channel-parallel main-1
arm main-fou convpar-base "" --set "$FOU"
arm branch-fou conv-channel-parallel main-fou --set "$FOU"
