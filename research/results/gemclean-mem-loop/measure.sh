#!/bin/bash
# SPDX-License-Identifier: MIT
# gemclean-mem step 1 and the fix's re-measure (research/gemclean-memlimit.md, section 8).
# S3L uses $GEM if set, else the worktree's gemclean.exe.
# Usage, inside one exclusive heavy_lock hold: measure.sh ARM WORKTREE [CASES...]
#   CASES: F1 F3 F1j16 B S3L (default all). The #34 cases (single-channel Hogbom, the
#   held-out pilot) through the extension, the selfcal pipeline B with the held-out
#   config, and S3L: the S3 replay (multiscale, 4 channels joined, 3 cycles, -j 16)
#   with -memory-limit 12 and no -multiscale-cache-gb.
set -uo pipefail
A=$1; W=$2; shift 2
CASES=${*:-F1 F3 F1j16 B S3L}
O=/d/rang/tmp/20261202-gemmem
PY=$W/.venv/Scripts/python.exe
PEAK=C:/Users/gijsm/Github/rang/research/results/gemclean-memlimit/scripts/peak.py
H=$O/pilot/H/pilot.ms
export RANG_FLOOR_HELD=D:/rang/outputs/20261103-gemclean-heldout/real
SCALES=0,21.602083646195844,43.20416729239169,86.40833458478338,172.81666916956675,345.6333383391335,691.266676678267,1382.533353356534
stamp() { echo "== $(date -u +%FT%TZ) $*"; }
img() { # TAG SIZE ACC THREADS
  local R=$O/runs/$A/$1; mkdir -p $R
  stamp $A $1 start
  RAYON_NUM_THREADS=$4 RANG_PEAK_JSON=$(cygpath -m $R/peak.json) $PY $PEAK $PY -m rang.gemclean \
    -name $(cygpath -m $R/image) -size $2 $2 -scale 3asec -weight briggs 0.5 -niter 1000000 -gain 0.1 \
    -nmiter 1000 -threshold 0.003 -j $4 -wgridder-accuracy $3 -data-column DATA -field 0 \
    -no-update-model-required -memory-report -memory-limit 1000 $(cygpath -m $H) > $R/gemclean.log 2>&1
  stamp $A $1 end rc=$?
}
cd $W
for c in $CASES; do case $c in
  F1) img F1 4096 1e-6 8 ;;
  F3) img F3 4096 1e-4 8 ;;
  F1j16) img F1j16 4096 1e-6 16 ;;
  B)
    R=$O/runs/$A/B; mkdir -p $R
    $PY examples/selfcal_grid.py prepare D --out $(cygpath -m $O/pilot) > $R/prepare.log 2>&1 && mkdir -p $O/pilot/B-$A && mv $O/pilot/D $O/pilot/B-$A/D
    $PY - $O/pilot/B-$A/D/config.yaml $R/config.yaml <<PYEOF
import sys, yaml
c = yaml.safe_load(open(sys.argv[1]))
c.get("data", {}).pop("memory_limit_gb", None)
if "data" in c and not c["data"]:
    del c["data"]
c["image"]["extra_args"] = ["-memory-report"]
yaml.safe_dump(c, open(sys.argv[2], "w"), sort_keys=False)
PYEOF
    stamp $A B start
    RAYON_NUM_THREADS=8 RANG_PEAK_JSON=$(cygpath -m $R/peak.json) $PY $PEAK $W/.venv/Scripts/rang-core.exe selfcal \
      $(cygpath -m $R/config.yaml) $(cygpath -m $O/pilot/B-$A/D/pilot.ms) --run-dir $(cygpath -m $R/run) > $R/out.log 2>&1
    stamp $A B end rc=$?
    rm -rf $O/pilot/B-$A ;;
  S3L)
    R=$O/runs/$A/S3L; mkdir -p $R
    stamp $A S3L start
    RANG_PEAK_JSON=$(cygpath -m $R/peak.json) $PY $PEAK ${GEM:-$W/core/target/release/gemclean.exe} -name $(cygpath -m $R/run) \
      -size 4096 4096 -scale 1asec -channels-out 4 -niter 1000000 -nmiter 3 -mgain 0.9 -auto-threshold 3 \
      -join-channels -fit-spectral-pol 2 -multiscale -multiscale-scales $SCALES -j 16 -memory-limit 12 \
      -memory-report -replay $(cygpath -m $O/dump/replay) > $R/out.txt 2>&1
    stamp $A S3L end rc=$? ;;
esac; done
