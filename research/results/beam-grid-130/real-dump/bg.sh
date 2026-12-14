#!/bin/bash
# research/beam-grid-130.md, real replay dump (2026-12-14). Run detached on nash:
#   setsid nohup bash bg.sh all > bg.log 2>&1 &
set -u
R=/home/gijs/rang-data/outputs/20261214-beam-grid-130
SRC=$R/src
G=$SRC/core/target/release/gemclean
LOCKPY="python3 /home/gijs/Github/rang/tools/heavy_lock.py run"
T="/usr/bin/time -v"
mkdir -p $R/logs $R/rp

build() {
  cd $SRC
  $LOCKPY --slots 10 --mem 16 -- nice -n 19 ionice -c3 $T -o $R/logs/build.time \
    cargo +1.93 build --release --manifest-path core/Cargo.toml --bin gemclean > $R/logs/build.log 2>&1
  echo "build rc=$?"
}

copy() {
  [ -e $R/in/dev-img-3k.ms ] && return 0
  mkdir -p $R/in
  $LOCKPY --slots 1 --mem 2 -- nice -n 19 ionice -c3 $T -o $R/logs/copy.time \
    cp -r /home/gijs/rang-data/dev-fixtures/dev-img-3k/dev-img-3k.ms $R/in/
  echo "copy rc=$?"
  chmod -R u+w $R/in/dev-img-3k.ms
}

dump() {
  [ -e $R/dump/replay-0007-psf2n.fits ] && return 0
  mkdir -p $R/dump $R/dumprun
  $LOCKPY --slots 10 --mem 32 -- nice -n 19 ionice -c3 $T -o $R/logs/dump.time \
    $G -name $R/dumprun/image -size 3072 3072 -scale 3asec -weight briggs 0.5 \
    -niter 1 -nmiter 1 -mgain 0.9 -auto-threshold 3.0 -j 10 -wgridder-accuracy 0.0001 \
    -channels-out 8 -join-channels -fit-spectral-pol 2 -auto-mask 5.0 -multiscale \
    -data-column CORRECTED_DATA -field 3 -unit-weights -no-update-model-required \
    -memory-limit 24 -replay-dump $R/dump $R/in/dev-img-3k.ms > $R/logs/dump.log 2>&1
  echo "dump rc=$?"
}

replay() { # tag, extra args
  local tag=$1; shift
  [ -e $R/rp/$tag-replay.json ] && return 0
  $LOCKPY --slots 10 --mem 24 -- nice -n 19 ionice -c3 $T -o $R/logs/rp-$tag.time \
    $G -replay -name $R/rp/$tag -size 3072 3072 -scale 3asec -niter 1000000 -mgain 0.9 \
    -auto-threshold 3.0 -channels-out 8 -join-channels -fit-spectral-pol 2 -auto-mask 5.0 -multiscale -j 10 \
    "$@" $R/dump > $R/logs/rp-$tag.log 2>&1
  echo "replay $tag rc=$?"
}

replays() {
  replay none
  replay f2 -beam-grid 2
  replay f1.5 -beam-grid 1.5
  replay f1.25 -beam-grid 1.25
}

all() { date -Is; build; date -Is; copy; date -Is; dump; date -Is; replays; date -Is; echo ALL-DONE; }

"$@"
