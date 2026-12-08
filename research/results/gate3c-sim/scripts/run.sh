#!/bin/bash
# SPDX-License-Identifier: MIT
# Simulation S of research/gate3c-attrib.md section 11 on nash. Steps are
# resumable by done markers; every heavy step takes the heavy lock itself.
# Usage: run.sh STEP...  steps: sim sky copy predict add pdirty pcheck D arms score
set -euo pipefail
R=$HOME/rang-data/outputs/20261208-gate3c-sim
B=$HOME/Build/tmp/20261208-gate3c-sim
WT=$HOME/Worktrees/rang/gate3c-sim
IN=$HOME/rang-data/outputs/20261207-gate3c-attrib/in
SIF=$HOME/rang-data/oracle-images/rang-o-casa_6.7.6.14.sif
SC=$WT/research/results/gate3c-sim/scripts
PY=$B/venv/bin/python
export RANG_HEAVY_LOCK=$HOME/rang-data/locks/heavy RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320
LOCK="python3 $HOME/Github/rang/tools/heavy_lock.py run"
NI="nice -n 19 ionice -c3"
mkdir -p $R/done $R/logs
GRID="-size 3072 3072 -scale 2asec -weight briggs 0.5 -wgridder-accuracy 0.0001 -channels-out 8 -join-channels -no-update-model-required"
CLEAN="-niter 10000000 -mgain 0.9 -auto-threshold 3.0 -auto-mask 5.0 -multiscale -fit-spectral-pol 2"
step() { echo "$(date -Is) $*" >> $R/steps.log; }
tv() { echo "/usr/bin/time -v -o $R/logs/$1.time"; }
gem() {  # name extra...
  local a=$1; shift; mkdir -p $R/$a
  $LOCK --slots 8 --mem 40 -- env RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8 $NI $(tv $a) timeout 4h \
    $PY -m rang.gemclean -name $R/$a/img "$@" > $R/logs/$a.out 2>&1
}
wsc() {  # name extra...
  local a=$1; shift; mkdir -p $R/$a/tmp
  $LOCK --slots 8 --mem 32 -- $NI $(tv $a) timeout 4h \
    apptainer exec --containall --env HOME=/tmp --env OMP_NUM_THREADS=8 --pwd /tmp \
    --bind $R/S.ms:/c/S.ms:ro --bind $R/$a:/p $SIF \
    wsclean -name /p/img $GRID $CLEAN "$@" -gridder wgridder -no-min-grid-resolution \
    -data-column DATA -j 8 -temp-dir /p/tmp /c/S.ms > $R/logs/$a.out 2>&1
  rm -rf $R/$a/tmp
}
run1() {
  local s=$1
  [ -e $R/done/$s ] && { step "skip $s"; return 0; }
  step "start $s"
  case $s in
    sim)
      $LOCK --slots 4 --mem 24 -- $NI $(tv sim) $PY $WT/examples/gemclean_bench_simulate.py $R/N.ms \
        --sky none --nant 64 --hours 2 --dt 8 --nchan 64 --fmin 856e6 --fmax 1712e6 \
        --size 3072 --scale 2 --noise-ujy 14.5 --noise-seed 20261208 --dec -50.8638611111 \
        > $R/logs/sim.out 2>&1 ;;
    sky) $NI $(tv sky) $PY $SC/mksky.py $IN $R/N.ms $R/truth > $R/logs/sky.out 2>&1 ;;
    copy) $NI $(tv copy) cp -a $R/N.ms $R/S.ms ;;
    predict)
      mkdir -p $R/tmp-predict
      $LOCK --slots 4 --mem 24 -- $NI $(tv predict) apptainer exec --containall --env HOME=/tmp \
        --env OMP_NUM_THREADS=4 --pwd /tmp --bind $R:/r $SIF \
        wsclean -predict -name /r/truth/M -size 3072 3072 -scale 2asec -channels-out 8 \
        -gridder wgridder -wgridder-accuracy 1e-6 -j 4 -temp-dir /r/tmp-predict /r/S.ms \
        > $R/logs/predict.out 2>&1
      rm -rf $R/tmp-predict ;;
    add)
      $LOCK --slots 2 --mem 8 -- $NI $(tv add) apptainer exec --containall --bind $R:/r --bind $SC:/s:ro $SIF \
        python3 /s/addmodel.py /r/S.ms /r/N.ms > $R/logs/add.out 2>&1 ;;
    pdirty) gem P -niter 0 $GRID -data-column MODEL_DATA -unit-weights $R/S.ms ;;
    pcheck) $NI $PY $SC/pcheck.py $R/truth $R/P/img $R/pcheck.json > $R/logs/pcheck.out 2>&1 ;;
    D) gem D -niter 0 $GRID -data-column DATA -unit-weights $R/N.ms ;;
    G) gem G $GRID $CLEAN -data-column DATA -unit-weights $R/S.ms ;;
    G6) gem G6 $GRID $CLEAN -multiscale-max-scales 6 -data-column DATA -unit-weights $R/S.ms ;;
    W1|W2) wsc $s ;;
    W6a|W6b) wsc $s -multiscale-max-scales 6 ;;
    arms)
      for a in G G6 W1 W2 W6a W6b; do "$0" $a & sleep 5; done; wait ;;
    score)
      $NI $(tv score) $PY $SC/score.py $R $R/../20261207-gate3c-attrib/a1.json $R/score.json ${VS4:-unset} \
        > $R/logs/score.out 2>&1; cat $R/logs/score.out ;;
  esac
  touch $R/done/$s; step "end $s"
}
for s in "$@"; do run1 $s; done
