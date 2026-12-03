#!/bin/bash
# F8: A0-target's tau and validation screens ahead of the chain (the coordinator, 2026-12-03), outside F8's
# lock but through admit.sh and the host's lock: the same commands as val-a0.sh and screens-r.sh. Every step
# is claimed first (NAME.outside), so the chain's submitted job waits and then finds NAME.done (admit.sh,
# test_admit.sh). A step that fails or passes 90 min stops this script and gives up the claims.
source $(dirname $0)/common.sh
a=A0; K=target; L=20; R=$O/$a-$K; FL=$FLT
SC="eso:10 sarao:1678312253:36 sarao:1678312253:40 sarao:1678312253:44"
ALL="$a-$K-tau $a-$K-screen-r5-eso-7"; for s in $SC; do ALL="$ALL $a-$K-screen-${s//:/-}"; done
for n in $ALL; do [ -f $O/$n.done ] || touch $O/$n.outside; done
trap 'for n in $ALL; do rm -f $O/$n.outside; done' EXIT
step(){ n=$1; shift; [ -f $O/$n.done ] && return 0; log "$n submitted (now.sh)"
  F8_JOB=$n bash $W/research/results/f8/admit.sh 8 48 /usr/bin/time -f "wall %e s rss %M KB" -o $O/$n.time env RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8 MKL_NUM_THREADS=8 timeout 5400 "$@" > $O/$n.now.log 2>&1
  rc=$?; [ $rc = 0 ] && touch $O/$n.done && log "$n done (now.sh)" && return 0; log "$n FAILED rc $rc (now.sh)"; exit 1; }
step $a-$K-tau $PY examples/f6_tau.py $R/tau --class $K --train-dir $R/train --shards $R/shards --level $L --degree 1 --flags-from $FL --data-root $D --sarao-root $C
$PY -c "
import json;m=json.load(open('$R/tau/method.json'));m['kappa']=None;m['method']='N5';m['note']='F8 arm A0: level 20, planes 0-7 and mask, W4 off'
json.dump(m,open('$R/method.json','w'),indent=1)"
for s in $SC; do step $a-$K-screen-${s//:/-} $PY examples/f7_gdrop_arms.py $R/screen-${s//:/-}.json --method $R/method.json --set $s --data-root $D --sarao-root $C --f8-development; done
step $a-$K-screen-r5-eso-7 $PY examples/f8_screen_r.py $R/screen-r5-eso-7.json --method $R/method.json --set eso:7 --r5-min 0.84 --flags-from $FLT --data-root $D --sarao-root $C --ao-sif $SIF --f8-development
log "now.sh: $a $K tau and screens done"
