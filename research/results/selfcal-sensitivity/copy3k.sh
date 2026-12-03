#!/bin/bash
# SPDX-License-Identifier: MIT
# the first rows' bytes of dev-img-3k's CORRECTED_DATA, FLAG and WEIGHT_SPECTRUM tiles, and the small files whole
set -euo pipefail
S=/d/rang/tmp/20261202-selfcal-sensitivity/fix3k
H=gijs@nash.ru.ac.za
R='rang-data/dev-fixtures/dev-img-3k'
N="nice -n 19 ionice -c3"
date -Is
ssh -o BatchMode=yes $H "cd $R && $N tar cf - --exclude=table.f12_TSM0 --exclude=table.f13_TSM0 --exclude=table.f14_TSM0 --exclude=table.f15_TSM0 ." | tar xf - -C $S
chmod -R u+w $S
for f in f13 f15 f14; do
  size=$(ssh -o BatchMode=yes $H "stat -c %s $R/dev-img-3k.ms/table.${f}_TSM0")
  take=$(( size * 76000 / 439425 ))
  ssh -o BatchMode=yes $H "$N head -c $take $R/dev-img-3k.ms/table.${f}_TSM0" > $S/dev-img-3k.ms/table.${f}_TSM0
  truncate -s $size $S/dev-img-3k.ms/table.${f}_TSM0
  echo "$(date -Is) $f $take of $size"
done
