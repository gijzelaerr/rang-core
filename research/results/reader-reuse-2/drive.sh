# SPDX-License-Identifier: MIT
# drive.sh: the reader-reuse-2 arms on nash (#460, #461), one job at a time,
# each its own shared heavy-lock hold: main (merge base 505b0023), bool
# (#461 alone) and reuse (#461 and #460), interleaved M B R three times on
# dev-smoke and on dev-cal; the read micro-benchmark first. compare.py gives
# the differences against main afterwards. Writes $R/DONE at the end.
R=~/rang-data/outputs/20261210-reader-reuse-2
L="python3 $HOME/Github/rang/tools/heavy_lock.py run"
W=~/Worktrees/rang
N="nice -n 19 ionice -c3"
log() { echo "$(date -u +%FT%TZ) $*" >> $R/drive.log; }
dir() { case $1 in main) echo $W/reader-reuse-2-main;; bool) echo $W/reader-reuse-2-bool;; reuse) echo $W/reader-reuse-2;; esac; }
log start
mkdir -p $R/runs $R/micro
if [ ! -d $R/micro/dev-smoke.ms ]; then
  cp -a ~/rang-data/dev-fixtures/dev-smoke/dev-smoke.ms $R/micro/dev-smoke.ms && chmod -R u+w $R/micro/dev-smoke.ms
fi
for arm in main bool reuse; do
  [ -f $R/micro/$arm.json ] && continue
  $L --slots 2 --mem 8 -- $N $R/$arm-venv/bin/python $R/read_micro.py $R/micro/dev-smoke.ms $R/micro/$arm.json 3 > $R/micro/$arm.log 2>&1
  log "micro $arm rc $?"
done
run() { # run <arm> <fixture> <tag>
  [ -f $R/runs/$2-$3-$1/bench.json ] && return
  ( cd $(dir $1) && timeout 7200 $L --slots 8 --mem 16 -- $N bash $R/bench.sh $1 $2 $3 > $R/runs/$2-$3-$1.log 2>&1 )
  log "$2 $3 $1 rc $?"
}
for fix in dev-smoke dev-cal; do
  for tag in r1 r2 r3; do
    for arm in main bool reuse; do
      run $arm $fix $tag
    done
  done
done
$R/main-venv/bin/python $R/compare.py $R/runs $R/compare.json > $R/compare.out 2>&1
log "done compare rc $?"
touch $R/DONE
