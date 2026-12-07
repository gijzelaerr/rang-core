#!/bin/bash
# F8 validation chain for arms A (set pooling) and C (12 hidden channels), research/f8-flagger.md
# sections 3 and 7. Runs after val-bsp.sh has built the venv, the image, the simulations and arm B's
# shards (C trains on B's shards). Scoring goes through the reference interpreter (method.json
# carries a `runtime`). Bookings: A's shard jobs as B's (200 / 32 GB); trainers 12 slots, 72 GB
# (A: one crop of every baseline per step, mapped shards; C: B's trainer peak 56 GB + 30 %).
source $(dirname $0)/common.sh
for f in build test sims-train sims-val fetch-reserved; do waitfor $f || exit 1; done  # val-bsp.sh makes them
screen(){ a=$1; K=$2; R=$3
  if [ $K = target ]; then
    for s in eso:10 sarao:1678312253:36 sarao:1678312253:40 sarao:1678312253:44; do
      job $a-$K-screen-${s//:/-} 8 48 $PY examples/f7_gdrop_arms.py $R/screen-${s//:/-}.json --method $R/method.json --set $s --data-root $D --sarao-root $C --f8-development || return 1
    done
  else
    job $a-$K-screen-luno-7 8 48 $PY examples/f7_gdrop_arms.py $R/screen-luno-MAIN_7.json --method $R/method.json --set luno:MAIN_7 --data-root $D || return 1
  fi; }
method(){ R=$1; a=$2; L=$3
  $PY -c "
import json;m=json.load(open('$R/tau/method.json'));m['kappa']=None;m['method']='N5';m['note']='F8 arm $a: level $L, W4 off'
json.dump(m,open('$R/method.json','w'),indent=1)"; }
armA(){ K=$1; L=$2; R=$O/A-$K; mkdir -p $R
  FL=$FLT; [ $K = calibrator ] && FL=$FLC
  SM=32; [ $K = calibrator ] && SM=64
  SA="--class $K --level $L --degree 1 --flags-from $FL --data-root $D --sarao-root $C --ao-sif $SIF --setpool"
  RL=""; [ $K = calibrator ] && RL="--reserved-luno $D/outputs/f5-20261120-reserved-fetch/objects"
  job A-$K-shards-validation 8 32 $PY examples/f6_shards.py $R/shards --role validation $SA || return 1
  job A-$K-shards-train 8 $SM $PY examples/f6_shards.py $R/shards --role train $SA $RL || return 1
  waitfor A-$K-train || return 1  # glacier-train-a.sh (GPU) writes the marker
  job A-$K-tau 8 48 $PY examples/f6_tau.py $R/tau --class $K --train-dir $R/train --shards $R/shards --level $L --degree 1 --flags-from $FL --data-root $D --sarao-root $C || return 1
  method $R A $L; screen A $K $R; }
armC(){ K=$1; L=$2; R=$O/C-$K; mkdir -p $R/shards/$K
  FL=$FLT; [ $K = calibrator ] && FL=$FLC
  for r in train validation; do ln -sfn $O/B-$K/shards/$K/$r $R/shards/$K/$r; done
  M=72; [ $K = calibrator ] && M=180
  job C-$K-train 12 $M $PY examples/f5_train.py $R/shards/$K $R/train/seed-2 --seed 2 --steps 30000 --device cpu --balance-real --hidden 12 || return 1
  job C-$K-tau 8 48 $PY examples/f6_tau.py $R/tau --class $K --train-dir $R/train --shards $R/shards --level $L --degree 1 --flags-from $FL --data-root $D --sarao-root $C || return 1
  method $R C $L; screen C $K $R; }
# A at level 70 for both classes (its per-baseline planes are level 70's); C at B's levels, on B's
# shards. PARTS selects parts (default all), so one part can be restarted without the others.
PARTS=${PARTS:-"A-target A-calibrator C-target C-calibrator"}
for p in $PARTS; do case $p in
  A-*) armA ${p#A-} 70 & ;;
  C-target) { waitfor B-target-shards-validation && waitfor B-target-shards-train && armC target 70; } & ;;
  C-calibrator) { waitfor B-calibrator-shards-validation && waitfor B-calibrator-shards-train && armC calibrator 20; } & ;;
esac; done
M=""; for p in $PARTS; do for x in $(markers ${p%-*}); do case $x in $p-*) M="$M $x";; esac; done; done
c=val-ac; [ "$PARTS" = "A-target A-calibrator C-target C-calibrator" ] || c=val-ac-$(echo $PARTS | tr " " +)
wait; finish $c $M
