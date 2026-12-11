#!/bin/bash
# issue #498 check: main with plane group 4 (default) vs 1 for the whole run; psf FITS hashes and PSF phase time.
set -u
R=/home/gijs/rang-data/outputs/20261211-gemclean-psf-mem-498
log=$R/group.log; MS=$R/dev-smoke.ms
COMMON=(-size 1536 1536 -scale 6asec -weight briggs -0.3 -niter 2000 -mgain 0.9 -auto-threshold 3
        -channels-out 2 -join-channels -data-column DATA -no-update-model-required -j 8 -field 3)
for g in 4 1; do
for mode in i iquv; do
  if [ $mode = iquv ]; then X=(-pol IQUV -join-polarizations -reorder); else X=(-pol I -no-reorder); fi
  out=$R/group/$mode-g$g; mkdir -p $out/tmp
  RANG_WGRIDDER_PLANE_GROUP=$g /usr/bin/time -v -o $out/time.txt $R/target-main/release/gemclean -name $out/img "${COMMON[@]}" "${X[@]}" -temp-dir $out/tmp $MS > $out/gemclean.log 2>&1; rc=$?
  (cd $out && sha256sum img*.fits > fits.sha256)
  s=$(python3 -c "import json;s=json.load(open(\"$out/img-report.json\"))[\"seconds\"];print(s[\"psf_and_beams\"], s[\"wall\"])")
  echo "$mode g$g rc=$rc psf_wall=$s rss_kB=$(awk -F": " "/Maximum resident/{print \$2}" $out/time.txt)" >> $log
done; done
echo DONE >> $log
