#!/bin/bash
# recheck-548: four queues, the same per-scan settings as 20261216-host185-sband (queue.sh, queue2.sh).
R=$HOME/rang-data/outputs/20261217-recheck-548
S=$R/sband185.sh
( bash $S S0 6 256 8 60; echo qA-done $(date -Is) >> $R/out/queue.log ) &
( bash $S S0 4 256 8 60; bash $S S0 2 512 8 48; echo qB-done $(date -Is) >> $R/out/queue.log ) &
( for x in "S0 1" "S0 3" "S0 5" "S0 7" "S1 1" "S1 2" "S1 3" "S1 4" "S1 5" "S1 6" "S1 7"; do set -- $x; bash $S $1 $2 512 8 48; done; echo qC-done $(date -Is) >> $R/out/queue.log ) &
( bash $R/a1.sh; echo qD-done $(date -Is) >> $R/out/queue.log ) &
wait
echo all-done $(date -Is) >> $R/out/queue.log
