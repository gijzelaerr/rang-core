#!/bin/bash
# WSClean 3.7 (rang-wsclean-native:3.7, WSL docker) dirty arms on A1 small's target, MS on WSL ext4.
set -eu
W=$HOME/Build/tmp/20261209-gate-no-small-inv; C=/mnt/c/Users/gijsm/Build/tmp/20261209-gate-no-small-inv
mkdir -p $W; rm -rf $W/a1.ms; cp -r $C/a1/a1-small.ms $W/a1.ms
U="$(id -u):$(id -g)"
docker run --rm --user $U --network none -e HOME=/tmp -v $W:/w -v $C/code:/code:ro --entrypoint "" \
  rang-formats-oracle:20261030 /opt/qc/bin/python -I /code/unit.py /w/a1.ms
rm -rf $C/a1-unit.ms; cp -r $W/a1.ms $C/a1-unit.ms
ws() { local arm=$1; shift; mkdir -p $W/$arm/tmp
  /usr/bin/time -f "%e s %M KB" -o $C/out/$arm.time docker run --rm --user $U --network none -e HOME=/tmp -v $W:/w -w /w rang-wsclean-native:3.7 \
    wsclean -name /w/$arm/T-dirty -size 2048 2048 -scale 1asec -weight briggs 0.5 -channels-out 4 -join-channels \
    -niter 0 -pol I -field 3 -data-column DATA -gridder wgridder -no-update-model-required -j 4 -temp-dir /w/$arm/tmp "$@" /w/a1.ms \
    > $C/out/$arm.log 2>&1
  rm -rf $W/$arm/tmp; mkdir -p $C/out/$arm; cp $W/$arm/*-dirty.fits $C/out/$arm/; }
mkdir -p $C/out
ws W4s -wgridder-accuracy 1e-4
ws W4n -wgridder-accuracy 1e-4 -no-min-grid-resolution
ws W6s -wgridder-accuracy 1e-6
ws W6n -wgridder-accuracy 1e-6 -no-min-grid-resolution
grep -H "Minimal inversion" $C/out/W*.log || true
