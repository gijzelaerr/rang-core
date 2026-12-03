# F8 chains on nash (research/f8-flagger.md): shared paths and the job wrapper (F7's form).
# Sourced by the chains; O (the run root) is fixed here.
source ~/.rang-env.sh
W=$HOME/Worktrees/rang/f8-flagger
PY=$W/.venv/bin/python
O=$HOME/rang-data/outputs/f8-20261128
D=$O/d   # F4-era inputs laid out as D:/rang (copied from glacier 2026-11-28; ESO137 linked)
C=$HOME/rang-data/outputs/dl2-data-20261119
SIF=${SIF:-$O/images/rang-aflag-aoflagger_3.5.0.sif}  # rebuilt before the chain (section 0)
FLC=$D/outputs/f4-20261111-06-shards-cal; FLT=$D/outputs/f4-20261111-07-shards-target
mkdir -p $O; cd $W
echo "$(date +%FT%T) chain $0 at $(git -C $W rev-parse --short HEAD)" >> $O/chain.log
log(){ echo "$(date +%FT%T) $*" >> $O/chain.log; }
# Host share (2026-12-02): F8's jobs first queue in F8's own lock (16 slots, 220 GB together, no
# lending), then admit.sh books them in the host's lock, only when they fit beside the UHF gate.
F8LOCK="env RANG_HEAVY_LOCK=$O/lock/heavy RANG_HEAVY_SLOTS=16 RANG_HEAVY_MEM_GB=220 RANG_HEAVY_LEND_MAX=0 python3 $HOME/Github/rang/tools/heavy_lock.py run"
mkdir -p $O/lock
# job NAME SLOTS GB command...: skipped when NAME.done exists; a failure leaves NAME.failed (never
# .done), and the waiters below stop on it. A job never holds F8's budget while the host has no room:
# admit.sh then returns 75 and the job queues again (2026-12-03).
job(){ n=$1; s=$2; m=$3; shift 3; [ -f $O/$n.done ] && return 0; rm -f $O/$n.failed; log "$n submitted"
  touch $O/$n.begun
  # trained on glacier: wait for its marker here, outside F8's lock (2026-12-03)
  while [ -f $O/$n.external ] && [ ! -f $O/$n.gpu-failed ] && ! { [ -f $O/$n.gpu-done ] && [ -f $O/${n%-train}/train/seed-2/weights.npz ]; }; do sleep 120; done
  while :; do
    git -C $W rev-parse HEAD > $O/$n.commit  # the code of the shards written from here on
    F8_RETRY=1 F8_JOB=$n $F8LOCK --slots $s --mem $m -- bash $W/research/results/f8/admit.sh $s $m /usr/bin/time -f "wall %e s rss %M KB" -o $O/$n.time env RAYON_NUM_THREADS=$s OMP_NUM_THREADS=$s MKL_NUM_THREADS=$s "$@" > $O/$n.log 2>&1
    rc=$?; [ $rc = 75 ] || break; sleep $((90 + RANDOM % 60))
  done
  # which commit wrote which shard (kept beside the shards: their bytes carry no commit)
  case $n in *-shards-*) d=$O/${n%%-shards-*}/shards; [ -d $d ] && find $d -name '*.npz' -newer $O/$n.begun -size +0 -printf "$(cat $O/$n.commit)	%P
" >> $d/commits.tsv;; esac
  [ $rc = 0 ] && touch $O/$n.done && log "$n done" && return 0
  touch $O/$n.failed; log "$n FAILED rc $rc"; return 1; }
waitfor(){ until [ -f $O/$1.done ]; do [ -f $O/$1.failed ] && { log "waiter: $1 failed"; return 1; }; sleep 600; done; }
# finish CHAIN MARKER...: CHAIN.done only if every MARKER.done exists, else CHAIN.failed
finish(){ c=$1; shift; miss=""; for x in "$@"; do [ -f $O/$x.done ] || miss="$miss $x"; done
  if [ -z "$miss" ]; then touch $O/$c.done; log "$c done"; else touch $O/$c.failed; log "$c FAILED, not done:$miss"; return 1; fi; }
TSCREENS="screen-eso-10 screen-sarao-1678312253-36 screen-sarao-1678312253-40 screen-sarao-1678312253-44"
markers(){ for a in "$@"; do for x in $TSCREENS; do echo $a-target-$x; done; echo $a-calibrator-screen-luno-7; done; }
