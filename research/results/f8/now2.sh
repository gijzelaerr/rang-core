#!/bin/bash
# F8: tau and validation screens of the later target arms ahead of F8's queue (the coordinator's exception of
# 2026-12-03 for the later arms), as now.sh did for A0: outside F8's lock, through admit.sh and the host's lock, one
# step at a time, with the chains' own commands (val-ac.sh, val-bsp.sh, screens-r.sh). Each step of an arm is
# claimed (NAME.outside) before it runs; the chains' and screens-r.sh's submitted jobs wait for it and then end
# without running (admit.sh, test_admit.sh). A step that fails or passes 90 min ends that arm's run and frees its
# claims. S and P wait for their GPU training. Usage: now2.sh ARM...
source $(dirname $0)/common.sh
K=target; FL=$FLT; L=70
SC="eso:10 sarao:1678312253:36 sarao:1678312253:40 sarao:1678312253:44"
names(){ echo "$1-$K-tau $1-$K-screen-r5-eso-7"; for s in $SC; do echo "$1-$K-screen-${s//:/-}"; done; }
free(){ for a in "$@"; do for n in $(names $a); do rm -f $O/$n.outside; done; done; }
trap 'free '"$*" EXIT
# no step may be running already, and an unfinished claim of an earlier run stops this one
for a in "$@"; do for n in $(names $a); do
  [ -e $O/$n.outside ] && { echo "REFUSED: $n is claimed"; trap - EXIT; exit 1; }
  ps -u $USER -o args= | grep -E "^/home/gijs/Worktrees/rang/f8-flagger/.venv/bin/python examples/" | grep -q -- "/$a-$K/screen-\|/$a-$K/tau " && { echo "REFUSED: a step of $a runs"; trap - EXIT; exit 1; }; done; done
for a in "$@"; do for n in $(names $a); do [ -f $O/$n.done ] || touch $O/$n.outside; done; done
step(){ n=$1; shift; [ -f $O/$n.done ] && { rm -f $O/$n.outside; return 0; }; log "$n submitted (now2.sh)"
  F8_NOW=1 F8_JOB=$n bash $W/research/results/f8/admit.sh 8 48 /usr/bin/time -f "wall %e s rss %M KB" -o $O/$n.time env RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8 MKL_NUM_THREADS=8 timeout 5400 "$@" > $O/$n.now.log 2>&1
  rc=$?; [ $rc = 0 ] && touch $O/$n.done && log "$n done (now2.sh)" && { rm -f $O/$n.outside; return 0; }; log "$n FAILED rc $rc (now2.sh)"; return 1; }
run(){ a=$1; R=$O/$a-$K; case $a in S|P) until [ -f $O/$a-$K-train.gpu-done ] && [ -f $R/train/seed-2/weights.npz ]; do [ -f $O/$a-$K-train.gpu-failed ] && { log "now2: $a training failed"; return 1; }; sleep 300; done;; esac
  T="$PY examples/f6_tau.py $R/tau --class $K --train-dir $R/train --shards $R/shards --level $L --degree 1 --flags-from $FL --data-root $D --sarao-root $C"
  step $a-$K-tau $T || return 1
  $PY -c "
import json;m=json.load(open('$R/tau/method.json'));m['kappa']=None;m['method']='N5';m['note']='F8 arm $a: level $L, W4 off'
json.dump(m,open('$R/method.json','w'),indent=1)"
  for s in $SC; do step $a-$K-screen-${s//:/-} $PY examples/f7_gdrop_arms.py $R/screen-${s//:/-}.json --method $R/method.json --set $s --data-root $D --sarao-root $C --f8-development || return 1; done
  step $a-$K-screen-r5-eso-7 $PY examples/f8_screen_r.py $R/screen-r5-eso-7.json --method $R/method.json --set eso:7 --r5-min 0.84 --flags-from $FLT --data-root $D --sarao-root $C --ao-sif $SIF --f8-development || return 1
  log "now2.sh: $a $K tau and screens done"; }
for a in "$@"; do run $a || { log "now2.sh: $a $K stopped"; free $a; }; done
