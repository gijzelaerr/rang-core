#!/bin/bash
# F8: tau and validation screens of the calibrator arms ahead of F8's queue (the coordinator's exception of 2026-12-03 for
# tau and screens, all arms), as now2.sh for targets: outside F8's lock, through admit.sh and the host's lock, one step at a
# time, with the chains' commands (val-ac.sh, val-bsp.sh: tau, G-drop on LUNO MAIN_7; screens-r.sh: R3 on MAIN_7).
# Every step not already running is claimed first; the chains' and screens-r.sh's jobs then wait and end without running
# it. An arm whose training is on the GPU waits for its weights. Usage: now3.sh ARM...
# runs NAME: whether that one step's own process is among the command lines on stdin (one pattern per step)
runs(){ local n=$1 a=${1%%-calibrator-*} p
  case $n in
    *-calibrator-tau) p="examples/f6_tau.py [^ ]*/f8-20261128/$a-calibrator/tau ";;
    *-calibrator-screen-luno-7) p="examples/f7_gdrop_arms.py [^ ]*/f8-20261128/$a-calibrator/screen-luno-MAIN_7.json";;
    *-calibrator-screen-r3-luno-7) p="examples/f8_screen_r.py [^ ]*/f8-20261128/$a-calibrator/screen-r3-luno-MAIN_7.json";;
    *) return 1;; esac
  grep -E "^/home/gijs/Worktrees/rang/f8-flagger/.venv/bin/python $p" > /dev/null; }
[ "$1" = --runs ] && { runs $2; exit $?; }  # test hook: process lines on stdin
source $(dirname $0)/common.sh
K=calibrator; FL=$FLC
lvl(){ case $1 in A) echo 70;; *) echo 20;; esac; }  # val-ac.sh: A at 70, C at B's 20; val-bsp.sh: B, S, P at 20
names(){ echo "$1-$K-tau $1-$K-screen-luno-7 $1-$K-screen-r3-luno-7"; }
mine=""; free(){ for n in $mine; do rm -f $O/$n.outside; done; }; trap free EXIT
for a in "$@"; do for n in $(names $a); do
  [ -f $O/$n.done ] && continue
  [ -e $O/$n.outside ] && { echo "REFUSED: $n is claimed"; trap - EXIT; exit 1; }
  if ps -u $USER -o args= | runs $n; then
    case $n in *-tau) echo "$n runs already (the chain's): not claimed"; continue;; *) echo "REFUSED: $n runs"; trap - EXIT; exit 1;; esac; fi
  touch $O/$n.outside; mine="$mine $n"; done; done
step(){ n=$1; shift; [ -f $O/$n.done ] && { rm -f $O/$n.outside; return 0; }; log "$n submitted (now3.sh)"
  F8_NOW=1 F8_JOB=$n bash $W/research/results/f8/admit.sh 8 48 /usr/bin/time -f "wall %e s rss %M KB" -o $O/$n.time env RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8 MKL_NUM_THREADS=8 timeout 5400 "$@" > $O/$n.now.log 2>&1
  rc=$?; [ $rc = 0 ] && touch $O/$n.done && log "$n done (now3.sh)" && { rm -f $O/$n.outside; return 0; }; log "$n FAILED rc $rc (now3.sh)"; return 1; }
run(){ a=$1; R=$O/$a-$K; L=$(lvl $a)
  until [ -f $R/train/seed-2/weights.npz ] || [ -f $R/train/seed-2/train.json ]; do
    [ -f $O/$a-$K-train.gpu-failed ] || [ -f $O/$a-$K-train.failed ] && { log "now3: $a training failed"; return 1; }; sleep 300; done
  if [ -e $O/$a-$K-tau.outside ]; then
    step $a-$K-tau $PY examples/f6_tau.py $R/tau --class $K --train-dir $R/train --shards $R/shards --level $L --degree 1 --flags-from $FL --data-root $D --sarao-root $C || return 1
  else until [ -f $O/$a-$K-tau.done ]; do [ -f $O/$a-$K-tau.failed ] && { log "now3: $a tau failed (chain)"; return 1; }; sleep 120; done; fi
  [ -f $R/method.json ] && [ $R/method.json -nt $R/tau/method.json ] || $PY -c "
import json;m=json.load(open('$R/tau/method.json'));m['kappa']=None;m['method']='N5';m['note']='F8 arm $a: level $L, W4 off'
json.dump(m,open('$R/method.json','w'),indent=1)"
  step $a-$K-screen-luno-7 $PY examples/f7_gdrop_arms.py $R/screen-luno-MAIN_7.json --method $R/method.json --set luno:MAIN_7 --data-root $D || return 1
  step $a-$K-screen-r3-luno-7 $PY examples/f8_screen_r.py $R/screen-r3-luno-MAIN_7.json --method $R/method.json --set luno:MAIN_7 --r3-max 1.35 --flags-from $FLC --data-root $D --ao-sif $SIF || return 1
  log "now3.sh: $a $K tau and screens done"; }
for a in "$@"; do run $a || log "now3.sh: $a $K stopped"; done
