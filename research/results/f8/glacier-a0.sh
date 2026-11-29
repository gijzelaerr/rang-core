#!/bin/bash
# F8 arm A0 on glacier: its SARAO-free shard parts (as glacier-f4era.sh), started after that
# chain so glacier stays within 12 slots / 36 GB. Copy with glacier-to-nash.sh afterwards.
set -u
W=/c/Users/gijsm/Worktrees/rang/f8-flagger; PY=$W/.venv/Scripts/python.exe
G=D:/rang/outputs/20261128-f8; cd $W
until [ -f $G/glacier-f4era.done ]; do sleep 300; done
LOCK="python C:/Users/gijsm/Github/rang/tools/heavy_lock.py run"
FLC=D:/rang/outputs/f4-20261111-06-shards-cal; FLT=D:/rang/outputs/f4-20261111-07-shards-target
log(){ echo "$(date +%FT%T) $*" >> $G/chain.log; }
job(){ n=$1; s=$2; m=$3; shift 3; [ -f $G/$n.done ] && return 0; log "$n start"; t0=$(date +%s)
  RAYON_NUM_THREADS=$s OMP_NUM_THREADS=$s $LOCK --slots $s --mem $m -- "$@" > $G/$n.log 2>&1 \
    && { touch $G/$n.done; log "$n done $(( $(date +%s) - t0 )) s"; } || { log "$n FAILED"; return 1; }; }
sh(){ K=$1; role=$2; FL=$FLT; SRC=eso,sim; X="--f4-realisations 8"
  [ $K = calibrator ] && { FL=$FLC; SRC=luno,sim; X=""; }; [ $role = validation ] && X=""
  job A0-$K-$role 4 12 $PY examples/f6_shards.py $G/A0-$K/shards --class $K --role $role --level 20 --degree 1 \
    --flags-from $FL --data-root D:/rang --sarao-root D:/rang --sources $SRC $X --setpool --setpool-planes A0; }
{ sh target validation; sh target train; } & { sh calibrator validation; sh calibrator train; } & wait
touch $G/glacier-a0.done; log "glacier A0 done"
