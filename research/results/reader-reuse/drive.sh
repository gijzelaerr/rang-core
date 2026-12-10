# SPDX-License-Identifier: MIT
# drive.sh: the #439 reader-reuse arms on nash, one at a time, main and branch
# interleaved (M B M B M B on dev-smoke, then one pair each of dev-img-3k and
# dev-cal), each job its own shared heavy-lock hold of 8 slots; the read
# micro-benchmark first; compare.py gives the differences afterwards.
R=~/rang-data/outputs/20261210-reader-reuse
L="python3 $HOME/Github/rang/tools/heavy_lock.py run"
M=~/Worktrees/rang/reader-reuse-main; BR=~/Worktrees/rang/reader-reuse
N="nice -n 19 ionice -c3"
log() { echo "$(date -u +%FT%TZ) $*" >> $R/drive.log; }
log start
mkdir -p $R/runs $R/micro
if [ ! -d $R/micro/dev-smoke.ms ]; then
  cp -a ~/rang-data/dev-fixtures/dev-smoke/dev-smoke.ms $R/micro/dev-smoke.ms && chmod -R u+w $R/micro/dev-smoke.ms
fi
for arm in main branch; do
  [ -f $R/micro/$arm.json ] && continue
  $L --slots 2 --mem 8 -- $N $R/$arm-venv/bin/python $R/read_micro.py $R/micro/dev-smoke.ms $R/micro/$arm.json 3 > $R/micro/$arm.log 2>&1
  log "micro $arm rc $?"
done
run() { # run <arm> <fixture> <tag> <mem>
  if [ $1 = main ]; then D=$M; else D=$BR; fi
  ( cd $D && timeout 7200 $L --slots 8 --mem $4 -- $N bash $R/bench.sh $1 $2 $3 > $R/runs/$2-$3-$1.log 2>&1 )
  log "$2 $3 $1 rc $?"
}
for tag in r1 r2 r3; do
  run main dev-smoke $tag 12
  run branch dev-smoke $tag 12
done
run main dev-img-3k r1 24
run branch dev-img-3k r1 24
run main dev-cal r1 12
run branch dev-cal r1 12
$R/main-venv/bin/python $R/compare.py $R/runs $R/compare.json > $R/compare.out 2>&1
log "done compare rc $?"
