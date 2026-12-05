#!/bin/bash
# SPDX-License-Identifier: MIT
# research/iquv-mem2.md: case Q (E2-N J1331+3030, phase 4's argv) on nash, side
# by side in one lock hold so the arms see the same load: GeMClean main, the
# branch and WSClean 3.7, each -j 4, /usr/bin/time -v for peak RSS and wall.
#   q.sh TAG:BINARY ...     BINARY a gemclean binary in $R, or "wsclean"
# CASE=cut images the small cut (cut.ms, no -field) with the same options.
set -u
R=/home/gijs/rang-data/outputs/20261205-iquv-mem2-32
export OMP_NUM_THREADS=4
q_g="-size 2048 2048 -scale 2asec -weight briggs 0.0 -niter 1000000 -mgain 0.9 -auto-threshold 3.0 -auto-mask 5 -wgridder-accuracy 0.0001 -channels-out 8 -join-channels -pol IQUV -join-polarizations -data-column DATA -field 1 -no-update-model-required -j 4"
q_w="-size 2048 2048 -scale 2asec -weight briggs 0.0 -channels-out 8 -join-channels -pol IQUV -join-polarizations -data-column DATA -gridder wgridder -wgridder-accuracy 0.0001 -no-update-model-required -no-small-inversion -j 4 -niter 1000000 -mgain 0.9 -auto-threshold 3.0 -auto-mask 5 -field 1"
ms=$R/q.ms
if [ "${CASE:-q}" = cut ]; then
  ms=$R/cut.ms; q_g=${q_g/-field 1 /}; q_w=${q_w/ -field 1/}
fi
one() {
  tag=${1%%:*}; bin=${1##*:}; o=$R/$tag; rm -rf $o; mkdir -p $o/tmp
  if [ "$bin" = wsclean ]; then
    cmd="wsclean -name $o/w -temp-dir $o/tmp $q_w $ms"
  else
    cmd="$R/$bin -name $o/image $q_g -memory-report -temp-dir $o/tmp $ms"
  fi
  s=$(date +%s)
  nice -n 19 ionice -c3 /usr/bin/time -v -o $o/time.txt $cmd > $o/log.txt 2>&1
  rc=$?
  echo "$(date -u +%FT%TZ) $tag ($bin) rc=$rc $(( $(date +%s) - s )) s peak $(grep Maximum $o/time.txt | tr -s ' \t' ' ') left=$(ls $o/tmp | wc -l)" >> $R/runs.log
  (cd $o && sha256sum *.fits *mask*.json > fits.sha256 2>/dev/null; rm -f *.fits; rm -rf tmp)
}
for a in "$@"; do one "$a" & done
wait
