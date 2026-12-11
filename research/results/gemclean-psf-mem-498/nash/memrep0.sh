#!/bin/bash
set -u
R=/home/gijs/rang-data/outputs/20261211-gemclean-psf-mem-498
log=$R/memrep0.log
export CARGO_BUILD_JOBS=8
(cd $R/wt-main/core && CARGO_TARGET_DIR=$R/target-main cargo build --release --bin gemclean) > $R/build-main.log 2>&1 || { echo "build failed" >> $log; echo DONE >> $log; exit 1; }
MS=$R/dev-smoke.ms
[ -d "$MS" ] || cp -a /home/gijs/rang-data/dev-fixtures/dev-smoke/dev-smoke.ms "$MS"
COMMON=(-size 1536 1536 -scale 6asec -weight briggs -0.3 -niter 2000 -mgain 0.9 -auto-threshold 3
        -channels-out 2 -join-channels -data-column DATA -no-update-model-required -j 8 -field 3)
for mode in i iquv; do
  if [ $mode = iquv ]; then X=(-pol IQUV -join-polarizations -reorder); else X=(-pol I -no-reorder); fi
  out=$R/memrep0/$mode; mkdir -p $out/tmp
  $R/target-main/release/gemclean -name $out/img "${COMMON[@]}" "${X[@]}" -memory-report -temp-dir $out/tmp $MS > $out/gemclean.log 2>&1
  echo "$mode rc=$?" >> $log
done
echo DONE >> $log
