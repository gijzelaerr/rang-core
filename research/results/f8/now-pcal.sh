#!/bin/bash
# F8: P-calibrator train shards out of val-bsp's order (the coordinator, 2026-12-04: nash has free slots, so they do not
# wait for B's calibrator screens; an ordering change only). The command is val-bsp.sh's arm P, class calibrator;
# the step is claimed first, so val-bsp's own job later finds it running (waits) or done (skips); admit.sh, test_admit.sh.
source $(dirname $0)/common.sh
n=P-calibrator-shards-train; R=$O/P-calibrator; K=calibrator; L=20; FL=$FLC
[ -f $O/$n.done ] && { echo "done already"; exit 0; }
[ -e $O/$n.outside ] && { echo "REFUSED: claimed already"; exit 1; }
touch $O/$n.outside; trap 'rm -f $O/$n.outside' EXIT; mkdir -p $R
SA="--class $K --level $L --degree 1 --flags-from $FL --data-root $D --sarao-root $C --ao-sif $SIF"
RL="--reserved-luno $D/outputs/f5-20261120-reserved-fetch/objects"
log "$n submitted (now-pcal.sh)"; touch $O/$n.begun; git -C $W rev-parse HEAD > $O/$n.commit
F8_NOW=1 F8_JOB=$n bash $W/research/results/f8/admit.sh 8 64 /usr/bin/time -f "wall %e s rss %M KB" -o $O/$n.time env RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8 MKL_NUM_THREADS=8 $PY examples/f6_shards.py $R/shards --role train $SA $RL --subarrays --twins > $O/$n.now.log 2>&1
rc=$?
find $R/shards -name '*.npz' -newer $O/$n.begun -size +0 -printf "$(cat $O/$n.commit)\t%P\n" >> $R/shards/commits.tsv
[ $rc = 0 ] && touch $O/$n.done && log "$n done (now-pcal.sh)" && exit 0
log "$n FAILED rc $rc (now-pcal.sh)"; exit 1
