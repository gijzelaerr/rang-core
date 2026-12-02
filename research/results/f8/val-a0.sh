#!/bin/bash
# F8 arm A0 (amendment F8-2, research/f8-flagger.md): arm A with only F3's planes 0-7 and the
# mask at level 20 as phi's input. Same steps and bookings as val-ac.sh's armA; its R screens
# come from screens-r.sh.
source $(dirname $0)/common.sh
for f in build test sims-train sims-val fetch-reserved; do waitfor $f || exit 1; done
a0(){ K=$1; L=20; R=$O/A0-$K; mkdir -p $R
  FL=$FLT; [ $K = calibrator ] && FL=$FLC
  SM=200; [ $K = calibrator ] && SM=64
  SA="--class $K --level $L --degree 1 --flags-from $FL --data-root $D --sarao-root $C --ao-sif $SIF --setpool --setpool-planes A0"
  RL=""; [ $K = calibrator ] && RL="--reserved-luno $D/outputs/f5-20261120-reserved-fetch/objects"
  job A0-$K-shards-validation 8 32 $PY examples/f6_shards.py $R/shards --role validation $SA || return 1
  job A0-$K-shards-train 8 $SM $PY examples/f6_shards.py $R/shards --role train $SA $RL || return 1
  job A0-$K-train 12 72 $PY examples/f8_setpool_train.py $R/shards/$K $R/train/seed-2 --seed 2 --steps 30000 --device cpu || return 1
  job A0-$K-tau 8 48 $PY examples/f6_tau.py $R/tau --class $K --train-dir $R/train --shards $R/shards --level $L --degree 1 --flags-from $FL --data-root $D --sarao-root $C || return 1
  $PY -c "
import json;m=json.load(open('$R/tau/method.json'));m['kappa']=None;m['method']='N5';m['note']='F8 arm A0: level 20, planes 0-7 and mask, W4 off'
json.dump(m,open('$R/method.json','w'),indent=1)"
  if [ $K = target ]; then
    for s in eso:10 sarao:1678312253:36 sarao:1678312253:40 sarao:1678312253:44; do
      job A0-$K-screen-${s//:/-} 8 48 $PY examples/f7_gdrop_arms.py $R/screen-${s//:/-}.json --method $R/method.json --set $s --data-root $D --sarao-root $C --f8-development || return 1
    done
  else
    job A0-$K-screen-luno-7 8 48 $PY examples/f7_gdrop_arms.py $R/screen-luno-MAIN_7.json --method $R/method.json --set luno:MAIN_7 --data-root $D || return 1
  fi; }
a0 target & a0 calibrator & wait; finish val-a0 $(markers A0)
