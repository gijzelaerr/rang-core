# SPDX-License-Identifier: MIT
# drive.sh: builds and the dev-fixture arms of #439 on nash, each job its own
# shared heavy-lock hold (8 slots), main and branch side by side per pair;
# compare.py gives the differences afterwards.
B=~/Build/tmp/20261209-reader-nozero
R=~/rang-data/outputs/20261209-reader-nozero
L="python3 $HOME/Github/rang/tools/heavy_lock.py run"
M=~/Worktrees/rang/reader-nozero-main; BR=~/Worktrees/rang/reader-nozero
N="nice -n 19 ionice -c3"
log() { echo "$(date -u +%FT%TZ) $*" >> $B/drive.log; }
log start
( $L --slots 8 --mem 8 -- $N bash $B/build.sh main $M > $B/build-main.log 2>&1; log "build main rc $?" ) &
( $L --slots 8 --mem 8 -- $N bash $B/build.sh branch $BR > $B/build-branch.log 2>&1; log "build branch rc $?" ) &
wait
pair() { # pair <fixture> <tag> [dev_bench args]
  FIX=$1; TAG=$2; shift 2
  ( cd $M && timeout 7200 $L --slots 8 --mem $MEM -- $N bash $B/bench.sh main $FIX $TAG "$@" > $B/$FIX-$TAG-main.log 2>&1; log "$FIX $TAG main rc $?" ) &
  sleep 5
  ( cd $BR && timeout 7200 $L --slots 8 --mem $MEM -- $N bash $B/bench.sh branch $FIX $TAG "$@" > $B/$FIX-$TAG-branch.log 2>&1; log "$FIX $TAG branch rc $?" ) &
  wait
}
MEM=12 pair dev-smoke r1
MEM=12 pair dev-smoke r2
MEM=24 pair dev-img-3k r1
MEM=24 pair dev-img-3k r2
MEM=12 pair dev-cal r1
$B/main-venv/bin/python $B/compare.py $R $R/compare.json > $B/compare.out 2>&1
log "done compare rc $?"
