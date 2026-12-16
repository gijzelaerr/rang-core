#!/usr/bin/env bash
# Step 0: badbaselines.json again, by research/results/gemclean-heldout-scripts/{avg,real2,bad}.sh
# with the 4eea9dff build of the cal2 rebuild (the commit that recorded the pilot).
. "$(dirname "$0")/env.sh"
B=$R/bad; mkdir -p $B/run/tmp
PY4="$C2/src/.venv/bin/python -I $C2/src/examples/gemclean_heldout_real.py"
SIF=$HOME/rang-data/oracle-images/rang-o-casa_6.7.6.14.sif
cd $B
[ -f prep2/meta.json ] || job bad-prep2 4 24 $PY4 prep $C2/cal2.ms $B/prep2 --size 4096 --scale 3
ls $B/prep2
[ -f $B/run/cal2-003-plain-model.fits ] || job bad-wsclean-plain 16 24 apptainer exec --containall --cleanenv --env HOME=/tmp,OMP_NUM_THREADS=16 \
  -B $C2:/data:ro -B $B/run:/run --pwd /run $SIF \
  wsclean -gridder wgridder -data-column DATA -field 0 -size 4096 4096 -scale 3asec -weight briggs 0.5 -pol I -j 16 -abs-mem 20 \
  -no-update-model-required -temp-dir /run/tmp -no-min-grid-resolution -wgridder-accuracy 1e-6 -niter 1000000 -nmiter 0 -gain 0.1 -mgain 0.8 \
  -abs-threshold 0.003 -no-fast-subminor -name /run/cal2-003-plain /data/cal2.ms
job bad-list 4 24 $PY4 badbaselines $B/prep2 $C2/cal2.ms $B/run/cal2-003-plain-model.fits $B/badbaselines.json --factor 5
cp $B/badbaselines.json "$W/20261103-gemclean-heldout/real/badbaselines.json"
sha256sum $B/badbaselines.json
echo BAD-DONE
