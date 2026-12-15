#!/bin/bash
# SPDX-License-Identifier: MIT
# Reference arm for cases532.sh: the same ten cases on main b9612fc8 (its own
# worktree, venv and release extension), since #528's FITS were deleted.
# Only W and O differ from cases532.sh.
# Issue #532 (research/gemclean-memlimit.md section 12.4): the ten extension
# cases of the #528 gate on branch memthread-532 (grid_n counts the held
# planes), glacier only. Reuses #528's pilots
# (D:/rang/outputs/20261215-psf-mem-528/{H,base}/pilot.ms) and its argv
# (results/gemclean-mem-528/scripts/run.sh, image step). Setup: a worktree of
# memthread-532 at $W with a venv and a release extension (maturin develop
# --release from the repo root). Then compare each case's E with M, and its
# FITS with #528's after arm (img/after/<tag>/).
set -euo pipefail
W=/c/Users/gijsm/Worktrees/rang/memthread-532-main
LOCK="python /c/Users/gijsm/Github/rang/tools/heavy_lock.py"
P=/d/rang/outputs/20261215-psf-mem-528
O=/d/rang/outputs/20261215-memthread-532-main
PEAK=$W/research/results/gemclean-mem-528/scripts/peak.py
PY=$W/.venv/Scripts/python.exe
H=$P/H/pilot.ms; B=$P/base/pilot.ms
stamp() { echo "== $(date -u +%FT%TZ) $*"; }
img() { # TAG MS SIZE ACC THREADS
  T=$1; MS=$2; S=$3; ACC=$4; J=$5
  R=$O/img/$T; [ -e $R ] && { echo "$R exists"; return; }
  mkdir -p $R; cd $W
  $LOCK run --slots $J --mem 12 -- env RAYON_NUM_THREADS=$J RANG_PEAK_JSON=$(cygpath -m $R/peak.json) bash -c "$(declare -f stamp); stamp $T start; $PY $PEAK $PY -m rang.gemclean -name $(cygpath -m $R/image) -size $S $S -scale 3asec -weight briggs 0.5 -niter 1000000 -gain 0.1 -nmiter 1000 -threshold 0.003 -j $J -wgridder-accuracy $ACC -data-column DATA -field 0 -no-update-model-required -memory-report -memory-limit 1000 $(cygpath -m $MS) > $R/gemclean.log 2>&1; echo exit \$?; stamp $T end"
}
img F1 $H 4096 1e-6 8
img F2 $H 2048 1e-6 8
img F3 $H 4096 1e-4 8
img F4 $H 2048 1e-4 8
img V1 $B 4096 1e-6 8
img V2 $B 2048 1e-6 8
img V3 $H 3072 1e-6 8
img V4 $B 4096 1e-4 8
img V5 $H 3072 1e-4 8
img F1j16 $H 4096 1e-6 16
echo cases done
