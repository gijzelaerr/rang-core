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
LOCK="python3 $HOME/Github/rang/tools/heavy_lock.py run"
mkdir -p $O; cd $W
echo "$(date +%FT%T) chain $0 at $(git -C $W rev-parse --short HEAD)" >> $O/chain.log
log(){ echo "$(date +%FT%T) $*" >> $O/chain.log; }
job(){ n=$1; s=$2; m=$3; shift 3; [ -f $O/$n.done ] && return 0; log "$n start"
  /usr/bin/time -f "wall %e s rss %M KB" -o $O/$n.time $LOCK --slots $s --mem $m -- nice -n 19 ionice -c3 env RAYON_NUM_THREADS=$s OMP_NUM_THREADS=$s MKL_NUM_THREADS=$s "$@" > $O/$n.log 2>&1 && touch $O/$n.done && log "$n done" || { log "$n FAILED"; return 1; }; }
