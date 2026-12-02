#!/bin/bash
# find-maxima-parallel: dev-smoke, main against branch, under one exclusive heavy_lock hold
# (research/find-maxima-parallel.md). Fixture copy and D's cfg on glacier from run-speed.
set -u
SCR=D:/rang/tmp/20261202-findmax/smoke
FIX=D:/rang/tmp/20261130-run-speed/fixtures
DCFG=D:/rang/tmp/20261130-run-speed/Dcfg
BENCH=C:/Users/gijsm/Worktrees/rang/find-maxima-parallel/tools/dev_bench.py
mkdir -p $SCR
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
arm main-1 findmax-base ""
arm branch-1 find-maxima-parallel main-1
arm main-2 findmax-base main-1
arm branch-2 find-maxima-parallel main-1
arm main-fou findmax-base "" --set "$FOU"
arm branch-fou find-maxima-parallel main-fou --set "$FOU"
