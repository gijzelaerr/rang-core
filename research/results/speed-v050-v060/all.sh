#!/usr/bin/env bash
# three holds in turn: dev-smoke, dev-cal, dev-img-3k; builds interleaved
L="env -u RANG_HEAVY_LOCK_HELD RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 python3 $HOME/Github/rang/tools/heavy_lock.py run --no-lend --slots 8"
B=$HOME/Build/tmp/20261206-bench-v050
F="nice -n 19 ionice -c3 $B/fixture.sh"
S=image.extra_args=[\"-multiscale-single\"]
$L --mem 16 -- $F dev-smoke v050:v050-r1:- main:main-r1:v050-r1 "main:single-r1:main-r1:$S" v050:v050-r2:v050-r1 main:main-r2:main-r1 "main:resync-off-r1:v050-r1:image.multiscale_fourier_resync=false" v050:v050-r3:v050-r1 main:main-r3:main-r1
$L --mem 48 -- $F dev-cal v050:v050-r1:- main:main-r1:v050-r1 v050:v050-r2:v050-r1 main:main-r2:main-r1 v050:v050-r3:v050-r1 main:main-r3:main-r1
$L --mem 32 -- $F dev-img-3k v050:v050-r1:- main:main-r1:v050-r1 "main:single-r1:main-r1:$S" v050:v050-r2:v050-r1 main:main-r2:main-r1
echo ALL-DONE
