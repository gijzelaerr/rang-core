#!/bin/bash
# zcopy.sh's outcome without the network: a stand-in for nash that gives no listing, and a set already complete.
Z=$(dirname $0)/zcopy.sh; T=$(mktemp -d); mkdir -p $T/g/X-calibrator/shards/calibrator/train $T/r/X-calibrator/shards/calibrator/train; f=0
export ZG=$T/g ZR=$T/r ZSLEEP=0
ZN="bash -c 'echo broken'" bash $Z X-calibrator train > /dev/null 2>&1; rc=$?
[ $rc = 1 ] && grep -q "zcopy FAILED" $T/g/chain-cal.log && echo "ok   no listing from nash: FAILED, rc 1" || { echo "FAIL no listing rc $rc"; f=1; }
d=$T/r/X-calibrator/shards/calibrator/train; printf 'abc' > $d/s1.npz; sha256sum < $d/s1.npz | cut -c1-64 > $d/s1.sha256; cp $d/s1.* $T/g/X-calibrator/shards/calibrator/train/
ZN="bash -c" bash $Z X-calibrator train > /dev/null 2>&1; rc=$?
[ $rc = 0 ] && grep -q "0 to send" $T/g/chain-cal.log && echo "ok   complete set: nothing sent, rc 0" || { echo "FAIL complete rc $rc"; tail -3 $T/g/chain-cal.log; f=1; }
rm -rf $T; exit $f
