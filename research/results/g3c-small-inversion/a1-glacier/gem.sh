#!/bin/bash
# GeMClean dirty arms (the worktree's venv) on the same matched-state MS copy, same argv as ws.sh.
set -eu
D=C:/Users/gijsm/Build/tmp/20261209-gate-no-small-inv
GEM=C:/Users/gijsm/Worktrees/rang/gate-no-small-inv/.venv/Scripts/gemclean.exe
for a in "G4 1e-4" "G6 1e-6"; do set -- $a; mkdir -p $D/out/$1
  s=$(date +%s.%N)
  $GEM -name $D/out/$1/image -size 2048 2048 -scale 1asec -weight briggs 0.5 -channels-out 4 -join-channels \
    -niter 0 -pol I -field 3 -data-column DATA -wgridder-accuracy $2 -j 4 $D/a1-unit.ms > $D/out/$1.log 2>&1
  echo "$1 $(echo "$(date +%s.%N) - $s" | bc) s" > $D/out/$1.time
done
