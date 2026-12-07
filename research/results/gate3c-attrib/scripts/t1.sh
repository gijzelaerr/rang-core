#!/bin/bash
# Tier 1 driver (research/gate3c-attrib.md A2) on nash. Steps are resumable by
# done markers; each heavy step takes the heavy lock itself, one at a time.
# Usage: t1.sh STEP...   steps: venv copy field w1 w2 cv g gp read
set -euo pipefail
R=$HOME/rang-data/outputs/20261207-gate3c-attrib/t1
B=$HOME/Build/tmp/20261207-gate3c-attrib
WT=$HOME/Worktrees/rang/gate3c-attrib
FIX0=$HOME/rang-data/dev-fixtures/dev-img-3k
FIX=$R
SIF=$HOME/rang-data/oracle-images/rang-o-casa_6.7.6.14.sif
SC=$WT/research/results/gate3c-attrib/scripts
export RANG_HEAVY_LOCK=$HOME/rang-data/locks/heavy RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320
LOCK="python3 $HOME/Github/rang/tools/heavy_lock.py run"
mkdir -p $R/done $R/logs $B
COMMON="-size 3072 3072 -scale 3asec -weight briggs 0.5 -niter 10000000 -mgain 0.9 -auto-threshold 3.0 -wgridder-accuracy 0.0001 -channels-out 8 -join-channels -fit-spectral-pol 2 -auto-mask 5.0 -multiscale -no-update-model-required -data-column CORRECTED_DATA"
field() { cat $R/field.txt; }
step() { echo "$(date -Is) $*" >> $R/steps.log; }
for s in "$@"; do
  [ -e $R/done/$s ] && { step "skip $s"; continue; }
  step "start $s"
  case $s in
    venv)
      $LOCK --slots 6 --mem 16 -- nice -n 19 ionice -c3 /usr/bin/time -v -o $R/logs/venv.time bash -c \
        "uv venv -q --python 3.12 $B/venv && uv pip install -q --python $B/venv/bin/python --index-url https://pypi.org/simple $WT scipy && $B/venv/bin/python -c 'import rang.core as c; print(c.extension().__file__)' && git -C $WT rev-parse HEAD > $B/venv/BUILD_COMMIT && sha256sum \$($B/venv/bin/python -c 'import rang.core as c; print(c.extension().__file__)') > $B/venv/EXT_SHA256" > $R/logs/venv.out 2>&1 ;;
    copy)
      $LOCK --slots 2 --mem 8 -- nice -n 19 ionice -c3 /usr/bin/time -v -o $R/logs/copy.time bash -c         "cp -a $FIX0/dev-img-3k.ms $R/dev-img-3k.ms && chmod -R u+w $R/dev-img-3k.ms && uv pip install -q --python $B/venv/bin/python --index-url https://pypi.org/simple python-casacore && $B/venv/bin/python $SC/addflagcat.py $R/dev-img-3k.ms"         > $R/logs/copy.out 2>&1 ;;
    field)
      $B/venv/bin/python -c "
from rang import core_ms
import numpy as np
with core_ms.open_table('$FIX/dev-img-3k.ms') as t:
    f = np.unique(np.asarray(t.getcol('FIELD_ID', 0, 20000)))
print(int(f[0]) if len(f) == 1 else f)" > $R/field.txt; cat $R/field.txt ;;
    w1|w2)
      mkdir -p $R/$s/tmp
      $LOCK --slots 8 --mem 32 -- nice -n 19 ionice -c3 /usr/bin/time -v -o $R/logs/$s.time timeout 3h \
        apptainer exec --containall --env HOME=/tmp --env OMP_NUM_THREADS=8 --pwd /tmp \
        --bind $R/dev-img-3k.ms:/c/dev-img-3k.ms:ro --bind $R/$s:/p $SIF sh -c \
        "wsclean -name /p/T-clean $COMMON -field $(field) -gridder wgridder -j 8 -temp-dir /p/tmp -no-min-grid-resolution /c/dev-img-3k.ms" \
        > $R/logs/$s.out 2>&1 ;;
    cv)
      python3 $SC/t1score.py $R/w2:T-clean $R/w1:T-clean $R/cv.json --dirty > $R/logs/cv.out 2>&1; cat $R/logs/cv.out ;;
    g|gp)
      thr=12; extra=""
      if [ $s = gp ]; then
        if [ -e $R/gp-accuracy ]; then extra="-wgridder-accuracy 0.00009"; else thr=8; fi
      fi
      mkdir -p $R/$s
      $LOCK --slots 12 --mem 40 -- env RAYON_NUM_THREADS=$thr OMP_NUM_THREADS=$thr nice -n 19 ionice -c3 \
        /usr/bin/time -v -o $R/logs/$s.time timeout 3h \
        $B/venv/bin/python -m rang.gemclean -name $R/$s/image $COMMON $extra -field $(field) $FIX/dev-img-3k.ms \
        > $R/logs/$s.out 2>&1 ;;
    read)
      python3 $SC/t1score.py $R/g:image $R/w1:T-clean $R/g-w1.json --dirty > $R/logs/read.out 2>&1
      python3 $SC/t1score.py $R/g:image $R/w2:T-clean $R/g-w2.json >> $R/logs/read.out 2>&1
      python3 $SC/t1score.py $R/gp:image $R/g:image $R/gp-g.json >> $R/logs/read.out 2>&1
      cat $R/logs/read.out ;;
  esac
  touch $R/done/$s; step "end $s"
done
