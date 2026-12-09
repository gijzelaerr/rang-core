#!/bin/bash
# g3c-small-inversion (research/g3c-small-inversion.md): -niter 0 dirty images of
# two proxies at gate 3c's geometry, WSClean 3.7 and GeMClean, arms of section 3.
#   bash g3s.sh prep U|S        build the proxy MS in the run root (matched state)
#   bash g3s.sh arm  U|S ARM    one imaging arm (see ARMS below)
# Every job: nice 19 + ionice -c3 inside nash's heavy_lock (main checkout copy).
set -euo pipefail
ROOT=${ROOT:-$HOME/rang-data/outputs/20261209-g3c-smallinv}
SIFD=$HOME/rang-data/oracle-images
KERN=$SIFD/rang-o-casa_6.7.6.14.sif
FORMATS=$SIFD/rang-formats-oracle_20261030.sif
NATIVE=$HOME/rang-data/oracles/wsclean-native-nash/rang-wsclean-native-nash_3.7.sif
GEMPY=$HOME/Build/tmp/20261126-uhf-gate/wheel2-venv/bin/python   # the gates' frozen wheel
LOCK="python3 $HOME/Github/rang/tools/heavy_lock.py run"
NICE="nice -n 19 ionice -c3"
HERE=$(cd "$(dirname "$0")" && pwd)
step=$1; ds=$2; arm=${3:-}
D=$ROOT/$ds; mkdir -p "$D"
case $ds in
  U) SCALE=3asec; COL=CORRECTED_DATA ;;   # dev-img-3k: D's CORRECTED_1GC, target scan 4
  S) SCALE=1asec; COL=DATA ;;             # S0 raw DATA, target scan 4
esac
# the gates' image argv (D/R/c3/rang-run/image/summary.json; s0-dev-3c.yaml differs only
# in -scale), with -niter 0, -field 0 or 3 as the proxy holds it, the proxy's column
COMMON="-size 6144 6144 -scale $SCALE -weight briggs 0.5 -niter 0 -mgain 0.9 -auto-threshold 3.0 -channels-out 8 -join-channels -fit-spectral-pol 2 -auto-mask 5.0 -multiscale -no-update-model-required"
FIELD=$([ "$ds" = U ] && echo 3 || echo 0)
t0=$(date +%s)
log() { echo "$(date -Is) $*" >> "$D/steps.log"; }
case $step in
prep)
  if [ "$ds" = U ]; then
    $LOCK --slots 2 --mem 4 -- $NICE cp -a $HOME/rang-data/dev-fixtures/dev-img-3k/dev-img-3k.ms "$D/in.ms"
    chmod -R u+w "$D/in.ms"   # the fixture is read-only (run_U.sh did this by hand)
  else
    cat > "$D/split.py" <<'PY'
from casatasks import mstransform
mstransform(vis="/src/1747682474-dev.ms", outputvis="/p/in.ms", field="A3528S", scan="4",
            datacolumn="data", chanaverage=True, chanbin=4, keepflags=True)
PY
    $LOCK --slots 2 --mem 16 -- $NICE apptainer exec --containall --env HOME=/tmp --pwd /tmp \
      --bind $HOME/rang-data/outputs/sband-gate-20261127/1747682474/dev:/src:ro --bind "$D:/p" \
      $KERN /opt/casa/bin/python -I /p/split.py > "$D/prep-split.out" 2>&1
  fi
  cp "$HERE/g3s_unit.py" "$D/"
  $LOCK --slots 1 --mem 4 -- $NICE apptainer exec --containall --env HOME=/tmp --pwd /tmp --bind "$D:/p" \
    $FORMATS /opt/qc/bin/python -I /p/g3s_unit.py /p/in.ms /p/unit.json > "$D/prep-unit.out" 2>&1
  if [ "$ds" = U ]; then   # added by hand on 2026-12-09 after the first WSClean arms failed
    cp "$HERE/g3s_flagcat.py" "$D/"
    $NICE apptainer exec --containall --pwd /tmp --bind "$D:/p" $FORMATS /opt/qc/bin/python -I /p/g3s_flagcat.py
  fi
  log "prep $ds rc=0 $(( $(date +%s) - t0 )) s" ;;
arm)
  # ARM: tool, accuracy, small inversion, threads, build
  case $arm in
    G4)   kind=gem; acc=1e-4 ;;
    G6)   kind=gem; acc=1e-6 ;;
    W4s)  kind=ws; acc=1e-4; nosi=0; j=8; sif=$KERN ;;
    W4n)  kind=ws; acc=1e-4; nosi=1; j=8; sif=$KERN ;;
    W6s)  kind=ws; acc=1e-6; nosi=0; j=8; sif=$KERN ;;
    W6n)  kind=ws; acc=1e-6; nosi=1; j=8; sif=$KERN ;;
    W4n1) kind=ws; acc=1e-4; nosi=1; j=1; sif=$KERN ;;
    N4n)  kind=ws; acc=1e-4; nosi=1; j=8; sif=$NATIVE ;;
    N4s)  kind=ws; acc=1e-4; nosi=0; j=8; sif=$NATIVE ;;
    *) echo "unknown arm $arm"; exit 2 ;;
  esac
  mkdir -p "$D/$arm"
  if [ $kind = gem ]; then
    $LOCK --slots 8 --mem 40 -- $NICE /usr/bin/time -v $GEMPY -m rang.gemclean -name "$D/$arm/$arm" \
      $COMMON -wgridder-accuracy $acc -data-column $COL -field $FIELD -unit-weights -j 8 "$D/in.ms" \
      > "$D/$arm.out" 2>&1
  else
    flag=$([ $nosi = 1 ] && echo "-no-min-grid-resolution" || true)
    mkdir -p "$D/tmp-$arm"
    $LOCK --slots $j --mem 16 -- $NICE /usr/bin/time -v apptainer exec --containall --env HOME=/tmp \
      --env OMP_NUM_THREADS=$j --pwd /tmp --bind "$D:/p" $sif sh -c \
      "wsclean -name /p/$arm/$arm $COMMON -wgridder-accuracy $acc -field $FIELD -gridder wgridder -data-column $COL -j $j -temp-dir /p/tmp-$arm $flag /p/in.ms" \
      > "$D/$arm.out" 2>&1
    rm -rf "$D/tmp-$arm"
  fi
  log "arm $ds $arm rc=0 $(( $(date +%s) - t0 )) s" ;;
esac
