#!/bin/bash
# F8 on glacier (research/f8-flagger.md, section 8; coordinator 2026-11-29: nash is held by the UHF
# gate for about two days). Builds the parts of every arm's shards that need no SARAO data: F2's
# simulations and the LUNO / ESO137 / simulation shards of arms B, S, P
# and A, with the same code, seeds and job order as nash's chain (F4-era jobs come first in
# f6_shards, so their seeds do not depend on the SARAO scans). The shards are then copied into
# nash's run root, where f6_shards' done markers skip them. The reserved LUNO groups stay on
# nash: their seeds follow the SARAO jobs in f6_shards' order. At most 12 slots / 36 GB here.
set -u
W=/c/Users/gijsm/Worktrees/rang/f8-flagger; PY=$W/.venv/Scripts/python.exe
G=D:/rang/outputs/20261128-f8; mkdir -p $G; cd $W
LOCK="python C:/Users/gijsm/Github/rang/tools/heavy_lock.py run"
FLC=D:/rang/outputs/f4-20261111-06-shards-cal; FLT=D:/rang/outputs/f4-20261111-07-shards-target
log(){ echo "$(date +%FT%T) $*" >> $G/chain.log; }
job(){ n=$1; s=$2; m=$3; shift 3; [ -f $G/$n.done ] && return 0; log "$n start"; t0=$(date +%s)
  RAYON_NUM_THREADS=$s OMP_NUM_THREADS=$s $LOCK --slots $s --mem $m -- "$@" > $G/$n.log 2>&1 \
    && { touch $G/$n.done; log "$n done $(( $(date +%s) - t0 )) s"; } || { log "$n FAILED"; return 1; }; }
log "glacier chain at $(git rev-parse --short HEAD)"
job sims-train 4 12 $PY examples/f2_simulate.py D:/rang/outputs/f2-20261106-02-sim-train f2sim-1 f2sim-2 f2sim-3 &
job sims-val 4 12 $PY examples/f2_simulate.py D:/rang/outputs/f2-20261106-01-sim-v f2sim-v &
wait
shards(){ a=$1; K=$2; L=$3; role=$4; extra=$5
  FL=$FLT; SRC=eso,sim; X="--f4-realisations 8"
  if [ $K = calibrator ]; then FL=$FLC; SRC=luno,sim; X=""; fi
  [ $role = validation ] && X=""
  job $a-$K-$role 4 12 $PY examples/f6_shards.py $G/$a-$K/shards --class $K --role $role --level $L --degree 1 \
    --flags-from $FL --data-root D:/rang --sarao-root D:/rang --sources $SRC $X $extra; }
{ shards B target 70 validation ""; shards B target 70 train ""; shards S target 70 train --subarrays; shards P target 70 train "--subarrays --twins"; } &
{ shards B calibrator 20 validation ""; shards B calibrator 20 train ""; shards S calibrator 20 train --subarrays; shards P calibrator 20 train "--subarrays --twins"; } &
{ shards A target 70 validation --setpool; shards A target 70 train --setpool; shards A calibrator 70 validation --setpool; shards A calibrator 70 train --setpool; } &
wait; touch $G/glacier-f4era.done; log "glacier chain done"
