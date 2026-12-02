#!/bin/bash
# SPDX-License-Identifier: MIT
# gemclean-mem: S3 replay byte-identity, main (3c39e073) against the fix, uncapped and with the
# channels at once capped by -memory-limit (research/gemclean-memlimit.md, section 8).
# Usage: ident.sh MAINEXE FIXEXE TAG  (one exclusive hold). Then: ident.sh hash TAG
O=/d/rang/tmp/20261202-gemmem
SCALES=0,21.602083646195844,43.20416729239169,86.40833458478338,172.81666916956675,345.6333383391335,691.266676678267,1382.533353356534
if [ "$1" = hash ]; then
  cd $O/ident-$2 && for d in *; do echo "$d $(cat $d/*.fits | sha256sum | cut -c1-16) $(grep -h 'channels at once' $d/out.txt | head -1 | cut -c1-60)"; done; exit 0
fi
MAIN=$1; FIX=$2; T=$3
one() { # arm exe path threads nmiter label [extra...]
  local a=$1 g=$2 p=$3 j=$4 nm=$5 l=$6; shift 6
  local opt=""; [ "$p" = fou ] && opt="-multiscale-fourier-resync"
  local d=$O/ident-$T/$l-$a; mkdir -p $d
  local s=$(date +%s.%N)
  $g -name $(cygpath -m $d/run) -size 4096 4096 -scale 1asec -channels-out 4 -niter 1000000 -nmiter $nm \
    -mgain 0.9 -auto-threshold 3 -join-channels -fit-spectral-pol 2 -multiscale -multiscale-scales $SCALES \
    $opt -j $j "$@" -replay $(cygpath -m $O/dump/replay) > $d/out.txt 2>&1
  echo "WALL $(awk "BEGIN{print $(date +%s.%N) - $s}") $l $a rc=$?"
}
# Limits that leave room for two lanes: resident at the loop's start (from S3L-fix's budget line) +
# the loop's images and major work space (4.875 GiB) + the caches' hold (10.0, fou 12.0) + 2.5 lanes (0.375 each).
R=$(grep -h 'channels at once' $O/runs/fix/S3L/out.txt | sed 's/.*budget \([0-9.]*\).*//' | awk '{print 12 - 4.875 - $1}')
for p in def fou; do
  H=10.0; [ $p = fou ] && H=12.0
  W2LIMIT=$(awk "BEGIN{print $R + 4.875 + $H + 0.94}")
  echo "resident $R GiB, w2 limit for $p: $W2LIMIT GiB"
  one main $MAIN $p 16 1 $p-j16-n1 -multiscale-cache-gb 30
  one fix $FIX $p 16 1 $p-j16-n1 -multiscale-cache-gb 30
  one fix $FIX $p 16 1 $p-j16-n1-w1 -multiscale-cache-gb 30 -memory-limit 1
  one fix $FIX $p 16 1 $p-j16-n1-w2 -multiscale-cache-gb 30 -memory-limit $W2LIMIT
  one main $MAIN $p 4 1 $p-j4-n1 -multiscale-cache-gb 30
  one fix $FIX $p 4 1 $p-j4-n1-w1 -multiscale-cache-gb 30 -memory-limit 1
  one main $MAIN $p 16 3 $p-j16-n3 -multiscale-cache-gb 30
  one fix $FIX $p 16 3 $p-j16-n3-w1 -multiscale-cache-gb 30 -memory-limit 1
  one fix $FIX $p 16 3 $p-j16-n3 -multiscale-cache-gb 30
done
one main $MAIN def 16 3 mask-j16-n3 -multiscale-cache-gb 30 -auto-mask 5
one fix $FIX def 16 3 mask-j16-n3-w1 -multiscale-cache-gb 30 -auto-mask 5 -memory-limit 1
W2LIMIT=$(awk "BEGIN{print $R + 4.875 + 10.0 + 0.94}")
one fix $FIX def 16 3 mask-j16-n3-w2 -multiscale-cache-gb 30 -auto-mask 5 -memory-limit $W2LIMIT
