#!/bin/bash
# prep.sh: copy the inputs into this task's own run root (issue #499), so no
# arm reads another task's directory. The manifest and the config are edited
# to point at the copies.
set -eu
R=~/rang-data/outputs/20261212-ionice-499
I=$R/inputs
mkdir -p $I/dev-fixtures $I/cfg
[ -e $I/dev-fixtures/dev-smoke ] || cp -a ~/rang-data/dev-fixtures/dev-smoke $I/dev-fixtures/dev-smoke
cp -a ~/rang-data/outputs/uhf-gate-20261126/D/cfg/uhf-dev.yaml ~/rang-data/outputs/uhf-gate-20261126/D/cfg/firstpass_UHF.yaml $I/cfg/
LSM=/home/gijs/rang-data/uhf/reference/hhhy-4r55/fitted.PKS1934.UBand.wsclean.cat.txt
cp -a $LSM $I/cfg/
chmod u+w $I/dev-fixtures/dev-smoke $I/dev-fixtures/dev-smoke/manifest.json $I/cfg/uhf-dev.yaml
sed -i "s#/home/gijs/rang-data/dev-fixtures/dev-smoke/dev-smoke.ms#$I/dev-fixtures/dev-smoke/dev-smoke.ms#" $I/dev-fixtures/dev-smoke/manifest.json
sed -i "s#$LSM#$I/cfg/$(basename $LSM)#" $I/cfg/uhf-dev.yaml
grep -n '"ms"' $I/dev-fixtures/dev-smoke/manifest.json | cut -c1-160
grep -n "lsm:" $I/cfg/uhf-dev.yaml
du -sh $I
