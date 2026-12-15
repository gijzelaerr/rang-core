#!/bin/bash
# SPDX-License-Identifier: MIT
# #528 gate on glacier (research/gemclean-memlimit.md section 11), adapted from
# results/gemclean-memlimit/scripts/run.sh. Usage: run.sh STEP [ARGS]
#   base                  the four-correlation pilot copy of $RANG_FLOOR_HELD/cal2.ms into $O/base
#   prepare               $O/H/pilot.ms: the base with the 128 held-out channels flagged (prepare D)
#   image ARM TAG MS SIZE ACC ext|bin THREADS [EXTRA...]
#                         one gemclean image (the selfcal round-1 argv of D's config); ARM is
#                         after (branch psf-mem-528) or before (main 7117cca1), each its own build
set -euo pipefail
A=/c/Users/gijsm/Worktrees/rang/psf-mem-528
LOCK="python /c/Users/gijsm/Github/rang/tools/heavy_lock.py"
O=/d/rang/outputs/20261215-psf-mem-528
PEAK=$A/research/results/gemclean-mem-528/scripts/peak.py
export RANG_FLOOR_HELD=D:/rang/outputs/20261215-psf-mem-528
stamp() { echo "== $(date -u +%FT%TZ) $*"; }
case $1 in
  base)
    cd $A
    $LOCK run --slots 1 --mem 6 -- $A/.venv/Scripts/python.exe examples/selfcal_grid.py base --out D:/rang/outputs/20261215-psf-mem-528 ;;
  prepare)
    cd $A; mkdir -p $O/H
    $LOCK run --slots 1 --mem 4 -- $A/.venv/Scripts/python.exe examples/selfcal_grid.py prepare D --out D:/rang/outputs/20261215-psf-mem-528
    mv $O/D/pilot.ms $O/H/pilot.ms; mv $O/D/holdout.json $O/H/; cp $O/D/config.yaml $O/H/config-D.yaml ;;
  image) # ARM TAG MS SIZE ACC ext|bin THREADS [EXTRA...]
    ARM=$2; T=$3; MS=$4; S=$5; ACC=$6; K=$7; J=$8; shift 8
    if [ $ARM = after ]; then W=$A; else W=/c/Users/gijsm/Worktrees/rang/psf-mem-528-before; fi
    PY=$W/.venv/Scripts/python.exe; R=$O/img/$ARM/$T
    [ -e $R ] && { echo "$R exists"; exit 1; }
    mkdir -p $R; cd $W
    if [ $K = bin ]; then G=$W/core/target/release/gemclean.exe; else G="$PY -m rang.gemclean"; fi
    MEM=12  # GB booked: the largest case (V1) peaked at 10.6 GiB on 2026-11-28
    $LOCK run --slots $J --mem $MEM -- env RAYON_NUM_THREADS=$J RANG_PEAK_JSON=$(cygpath -m $R/peak.json) bash -c "$(declare -f stamp); stamp $ARM $T start; $PY $PEAK $G -name $(cygpath -m $R/image) -size $S $S -scale 3asec -weight briggs 0.5 -niter 1000000 -gain 0.1 -nmiter 1000 -threshold 0.003 -j $J -wgridder-accuracy $ACC -data-column DATA -field 0 -no-update-model-required -memory-report $* $(cygpath -m $MS) > $R/gemclean.log 2>&1; echo exit \$?; stamp $ARM $T end" ;;
  *) echo "unknown step $1"; exit 2 ;;
esac
