#!/bin/bash
# Issue #217 on nash: the synthetic MS, rang's arms, WSClean 3.6 and 3.7 arms
# and the comparison, each step under the shared heavy lock.
#   (setsid nohup bash run.sh > run.log 2>&1 < /dev/null &)
set -euo pipefail
RUN=$HOME/rang-data/outputs/20261215-wstack-217
SRC=$HOME/rang-data/outputs/20261214-l1-oracle/src3          # rang main 8b1ec134
PY=$HOME/rang-data/outputs/20261214-l1-oracle/venv-rang3/bin/python
SIF36=$HOME/rang-data/stimela-sif/stimela_wsclean_1.8.0.sif   # WSClean 3.6 (2025-02-07)
export RANG_HEAVY_LOCK=$HOME/rang-data/locks/heavy RANG_HEAVY_SLOTS=44
export RANG_HEAVY_MEM_GB=320 RANG_HEAVY_NICE=19 RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8
LOCK="python3 $SRC/tools/heavy_lock.py run --slots 8 --mem 24 -- nice -n 19 ionice -c3"
cd "$RUN"
stamp() { echo "$1 $(date +%s)" >> "$RUN/timings.txt"; }

stamp make-ms-start
[ -d sim.ms ] || $LOCK $PY wstack_217.py make-ms "$RUN/sim.ms"
stamp make-ms-end

stamp rang-start
$LOCK $PY wstack_217.py rang "$RUN/sim.ms" "$RUN/rang"
stamp rang-end

common="-size 2000 2000 -scale 2asec -pol I -weight natural -niter 0 -no-reorder
 -no-min-grid-resolution -j 8 -abs-mem 16"
arm_args() {
  case $1 in
    wgrid) echo "-gridder wgridder -wgridder-accuracy 1e-6" ;;
    wstack) echo "-gridder wstacking -wstack-nwlayers 64 -wstack-kernel-size 7 -padding 1.2" ;;
    wstack-l256-k15-p2) echo "-gridder wstacking -wstack-nwlayers 256 -wstack-kernel-size 15 -padding 2.0" ;;
  esac
}
for version in wsc36 wsc37; do
  mkdir -p "$RUN/$version"
  if [ $version = wsc36 ]; then
    WSC="apptainer exec --bind $RUN:$RUN $SIF36 wsclean"
  else
    WSC="/usr/bin/wsclean"
  fi
  $WSC -version > "$RUN/$version/version.txt" 2>&1 || true
  for column in DATA CENTRE_DATA; do
    for arm in wgrid wstack wstack-l256-k15-p2; do
      stamp "$version/$column-$arm-start"
      # shellcheck disable=SC2086
      $LOCK $WSC $common $(arm_args $arm) -data-column $column \
        -name "$RUN/$version/$column-$arm" "$RUN/sim.ms" > "$RUN/$version/$column-$arm.log" 2>&1
      stamp "$version/$column-$arm-end"
      rm -f "$RUN/$version/$column-$arm-image.fits" "$RUN/$version/$column-$arm-psf.fits"
    done
  done
done

$PY wstack_217.py compare "$RUN" "$RUN/wstack_217.json"
stamp done
