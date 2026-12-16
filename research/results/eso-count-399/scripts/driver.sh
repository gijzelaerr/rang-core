#!/bin/bash
# #399 on nash: flag ESO 137-006 scans 9-11 at the native resolution, split 8x, then the
# DI chain (K1/G1 60 s) on the split; antenna reads after each step. Resumable by the
# done-markers in logs/. Every step nice 19 / ionice idle under a shared heavy_lock hold.
# The zarr stores are read in place, read-only.
set -u
R=/home/gijs/rang-data/outputs/20261215-eso-count-399
W=/home/gijs/Worktrees/rang/eso-count-399
E=/home/gijs/rang-data/e2-a/ESO137
PY=$R/venv/bin/python
RC=$R/venv/bin/rang-core
S=$R/scripts
LOCK="python3 /home/gijs/Github/rang/tools/heavy_lock.py run"
LIMIT_G=9800
cd $R || exit 1
used() { quota -s 2>/dev/null | awk '/G/ {for (i=1;i<=NF;i++) if ($i ~ /G$/) {sub("G","",$i); print $i; exit}}'; }
guard() { # guard NEED_G STEP
  u=$(used)
  echo "$(date -Is) quota used ${u}G, step $2 needs ${1}G, limit ${LIMIT_G}G" >> logs/quota.log
  [ -n "$u" ] && [ $((u + $1)) -le $LIMIT_G ] || { echo "$(date -Is) stop before $2: quota" >> logs/quota.log; exit 3; }
}
step() { # step NAME SLOTS MEM cmd...
  name=$1 sl=$2 mem=$3; shift 3
  [ -f logs/$name.done ] && grep -q "^exit 0 " logs/$name.done && return 0
  date -Is > logs/$name.start
  nice -n 19 ionice -c3 $LOCK --slots $sl --mem $mem -- \
    /usr/bin/time -v -o logs/$name.time "$@" > logs/$name.log 2>&1
  rc=$?
  echo "exit $rc $(date -Is)" > logs/$name.done
  [ $rc -eq 0 ] || { echo "step $name failed rc=$rc" >&2; exit 1; }
}
[ -f logs/build.done ] && grep -q "^exit 0 " logs/build.done || exit 1
cp $W/research/results/e2-acceptance-scripts/mk_rfi_flagging_calibrator_fields_firstpass.yaml $R/ 2>/dev/null
cp $S/flag-native.yaml $S/di-avg.yaml $S/firstpass-avg8.yaml $R/
if [ ! -f logs/convert.done ]; then guard 200 convert; fi
step convert 2 8 env PYTHONPATH=$W $PY $W/research/results/e2-acceptance-scripts/e2_convert.py \
  build $R/native.ms $E/ms1_primary.zarr:MAIN_4 $E/ms1_target.zarr:MAIN_4 $E/ms1_primary.zarr:MAIN_5
$RC config check flag-native.yaml native.ms > logs/check-flag.log 2>&1; echo "exit $?" >> logs/check-flag.log
step flag 8 40 $RC run flag-native.yaml native.ms --run-dir run-flag
step ants-native 1 8 $PY $S/ants.py native.ms ants-native.json native-after-flag
if [ ! -f logs/split.done ]; then guard 40 split; fi
step split 2 8 $RC split native.ms avg.ms --chanbin 8
step checksplit 1 8 $PY $S/checksplit.py native.ms avg.ms checksplit.json
step ants-split 1 4 $PY $S/ants.py avg.ms ants-split.json split
$RC config check di-avg.yaml avg.ms > logs/check-di.log 2>&1; echo "exit $?" >> logs/check-di.log
step di 8 40 $RC run di-avg.yaml avg.ms --run-dir run-di
date -Is > logs/driver.done
