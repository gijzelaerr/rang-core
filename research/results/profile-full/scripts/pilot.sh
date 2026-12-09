# SPDX-License-Identifier: MIT
# pilot on dev-smoke (a cut of D, flags before D's flag stage): py-spy overhead and visibility,
# and an end-to-end test of flag.sh and image.sh (image at 1,536^2 x 6" on DATA)
set -x
R=~/rang-data/outputs/20261209-profile-full; P=$R/pilot
mkdir -p $P; cd $P
SRC=~/rang-data/dev-fixtures/dev-smoke/dev-smoke.ms
for arm in plain spy; do
  rm -rf $P/ms-$arm.ms; cp -a $SRC $P/ms-$arm.ms
  MS=$P/ms-$arm.ms FLAGVER=none O=$P/flag-$arm bash $R/flag.sh $arm
  echo "flag $arm rc $(cat $P/flag-$arm/rc)"
done
for arm in plain spy; do
  MS=$P/ms-plain.ms FLAGVER=none COLUMN=DATA SIZE=1536 SCALE=6asec O=$P/image-$arm bash $R/image.sh $arm 12
  echo "image $arm rc $(cat $P/image-$arm/rc)"
done
grep -H "Elapsed\|Maximum resident" $P/*/time.txt
echo PILOT_DONE
