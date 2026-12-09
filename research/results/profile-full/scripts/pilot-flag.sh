# SPDX-License-Identifier: MIT
# pilot flag arms again: the fixture copy is read-only (cp -a), so chmod u+w first
set -x
R=~/rang-data/outputs/20261209-profile-full; P=$R/pilot
SRC=~/rang-data/dev-fixtures/dev-smoke/dev-smoke.ms
for arm in plain spy; do
  rm -rf $P/ms-$arm.ms $P/ms-$arm.ms.flagversions $P/flag-$arm; cp -a $SRC $P/ms-$arm.ms; chmod -R u+w $P/ms-$arm.ms
  MS=$P/ms-$arm.ms FLAGVER=none O=$P/flag-$arm bash $R/flag.sh $arm
  echo "flag $arm rc $(cat $P/flag-$arm/rc)"; tail -n 3 $P/flag-$arm/stage.log
done
grep -H "Elapsed\|Maximum resident" $P/flag-*/time.txt
echo PILOTFLAG_DONE
