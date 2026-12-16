#!/bin/bash
# #537/#538 on nash (host-537-538): rebuild eso-count-399's native-flagged ESO 137-006
# MS (scans 9-11), time `rang-core split --chanbin 8` on it under a SHARED (1 slot, was exclusive until 19:42)
# heavy_lock hold, check the output byte for byte against the pre-#538 split
# (dbaf38e2's split.py) on a row subset, then K0 and G0 with K0 pre-applied and
# average_time: true on the split's own WEIGHT and SIGMA. Resumable by the done-markers
# in logs/. Every step nice 19 / ionice idle; shared holds throughout (the timed split too, labelled shared host).
set -u
R=/home/gijs/rang-data/outputs/20261216-host-537-538
W=/home/gijs/Worktrees/rang/host-537-538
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
  [ -n "$u" ] && [ $((u + $1)) -le $LIMIT_G ] || { echo "$(date -Is) stop before $2: quota" >> logs/quota.log; echo "quota stop $2" > logs/driver.done; exit 3; }
}
run_step() { # run_step NAME LOCKARGS... -- cmd...   (LOCKARGS empty: exclusive)
  name=$1; shift
  la=(); while [ "$1" != "--" ]; do la+=("$1"); shift; done; shift
  [ -f logs/$name.done ] && grep -q "^exit 0 " logs/$name.done && return 0
  date -Is > logs/$name.start
  nice -n 19 ionice -c3 $LOCK "${la[@]}" -- \
    /usr/bin/time -v -o logs/$name.time "$@" > logs/$name.log 2>&1
  rc=$?
  echo "exit $rc $(date -Is)" > logs/$name.done
  [ $rc -eq 0 ] || { echo "step $name failed rc=$rc" >&2; echo "failed $name rc=$rc $(date -Is)" > logs/driver.done; exit 1; }
}
step() { n=$1 sl=$2 mem=$3; shift 3; run_step $n --slots $sl --mem $mem -- "$@"; }
rm -f logs/driver.done
cp $W/research/results/e2-acceptance-scripts/mk_rfi_flagging_calibrator_fields_firstpass.yaml $R/
cp $S/flag-native.yaml $S/di-avg.yaml $S/firstpass-avg8.yaml $S/di-g0.yaml $R/
step build 8 16 bash $S/build.sh
if [ ! -f logs/convert.done ]; then guard 200 convert; fi
step convert 2 8 env PYTHONPATH=$W $PY $W/research/results/e2-acceptance-scripts/e2_convert.py \
  build $R/native.ms $E/ms1_primary.zarr:MAIN_4 $E/ms1_target.zarr:MAIN_4 $E/ms1_primary.zarr:MAIN_5
$RC config check flag-native.yaml native.ms > logs/check-flag.log 2>&1; echo "exit $?" >> logs/check-flag.log
step flag 8 40 $RC run flag-native.yaml native.ms --run-dir run-flag
step ants-native 1 8 $PY $S/ants.py native.ms meas/ants-native.json native-after-flag
# the reference before the timed split: subset, then pre-#538 and head splits of it
step subset 1 8 $PY $S/subset.py native.ms sub.ms meas/subset-rows.npy
$RC listobs sub.ms > logs/listobs-sub.log 2>&1; echo "exit $?" >> logs/listobs-sub.log
step split-sub-old 1 8 $PY $S/splitold.py $S/split_dbaf38e2.py sub.ms sub-old.ms --chanbin 8
step split-sub-new 1 8 $RC split sub.ms sub-new.ms --chanbin 8
if [ ! -f logs/split.done ]; then guard 40 split; fi
# shared, not exclusive: exclusive drained nash 7 h (coordinator 19:42); split at 219feaa5 is single-threaded numpy (sub split 98% CPU, 1.2 GB RSS, 256 MB blocks)
step split 1 16 $RC split native.ms avg.ms --chanbin 8
step compare 1 8 $PY $S/compare.py sub-old.ms sub-new.ms avg.ms meas/subset-rows.npy meas/compare.json
step checksplit 1 8 $PY $S/checksplit.py native.ms avg.ms meas/checksplit.json
step ants-split 1 4 $PY $S/ants.py avg.ms meas/ants-split.json split
step sigma 1 4 $PY $S/sigma_scan9.py
$RC config check di-g0.yaml avg.ms > logs/check-di.log 2>&1; echo "exit $?" >> logs/check-di.log
step di-g0 8 40 $RC run di-g0.yaml avg.ms --run-dir run-di-g0
echo "ok $(date -Is)" > logs/driver.done
