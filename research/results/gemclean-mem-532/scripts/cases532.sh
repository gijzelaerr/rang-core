#!/bin/bash
# SPDX-License-Identifier: MIT
# Issue #532 (research/gemclean-memlimit.md section 12.4): the checks at 16
# threads that section 8.5 asked for, on branch memthread-532, glacier only.
# Reuses #528's pilots (D:/rang/outputs/20261215-psf-mem-528/{H,base}/pilot.ms)
# and its argv (results/gemclean-mem-528/scripts/run.sh, image step).
# Setup: a worktree of memthread-532 at $W with a venv and a release extension
# (maturin develop --release from the repo root).
set -euo pipefail
W=/c/Users/gijsm/Worktrees/rang/memthread-532
LOCK="python /c/Users/gijsm/Github/rang/tools/heavy_lock.py"
P=/d/rang/outputs/20261215-psf-mem-528
O=/d/rang/outputs/20261215-memthread-532
PEAK=$W/research/results/gemclean-mem-528/scripts/peak.py
PY=$W/.venv/Scripts/python.exe
H=$P/H/pilot.ms; B=$P/base/pilot.ms
stamp() { echo "== $(date -u +%FT%TZ) $*"; }
img() { # TAG MS SIZE ACC THREADS [EXTRA...]
  T=$1; MS=$2; S=$3; ACC=$4; J=$5; shift 5
  R=$O/img/$T; [ -e $R ] && { echo "$R exists"; return; }
  mkdir -p $R; cd $W
  $LOCK run --slots $J --mem 12 -- env RAYON_NUM_THREADS=$J RANG_PEAK_JSON=$(cygpath -m $R/peak.json) bash -c "$(declare -f stamp); stamp $T start; $PY $PEAK $PY -m rang.gemclean -name $(cygpath -m $R/image) -size $S $S -scale 3asec -weight briggs 0.5 -niter 1000000 -gain 0.1 -nmiter 1000 -threshold 0.003 -j $J -wgridder-accuracy $ACC -data-column DATA -field 0 -no-update-model-required -memory-report $* $(cygpath -m $MS) > $R/gemclean.log 2>&1; echo exit \$?; stamp $T end"
}
img F1j16 $H 4096 1e-6 16 -memory-limit 1000
img F2j16 $H 2048 1e-6 16 -memory-limit 1000
img F3j16 $H 4096 1e-4 16 -memory-limit 1000
img F4j16 $H 2048 1e-4 16 -memory-limit 1000
img V4j16 $B 4096 1e-4 16 -memory-limit 1000
img F1j16-lim8 $H 4096 1e-6 16 -memory-limit 8   # must now run (E 7.94 GiB)
img V4-lim8 $B 4096 1e-4 8 -memory-limit 8       # must now run (E 7.80 GiB)
echo cases done
