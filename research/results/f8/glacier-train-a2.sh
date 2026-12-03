#!/bin/bash
# The trainer loop of glacier-train-a.sh alone, with gpu_gate.py (2026-12-03): that script's own loop ended
# when its arms were held, and its copier goes on.
# F8 arms A and A0 on glacier's GPU (research/f8-flagger.md, section 8; host decided by the timing in
# section 10). Two loops, 2026-12-03:
# - copier: every 10 minutes, for each arm and class, copies the shards nash has finished (each has its
#   .sha256, written after the file) and glacier lacks to D:/rang/outputs/20261128-f8. Once nash's
#   training and validation jobs are both done, the full list is compared, every shard hashed against
#   nash's sidecar, a bad one copied again; only then ARM-CLASS-copy.ok is written.
# - trainer: takes whichever arm has copy.ok, trains seed 2 in WSL under gpu_run.py (resumable; yields
#   before others' bookings: exit 3, run again), copies the train directory back and writes nash's
#   ARM-CLASS-train.done, or .failed. A partial set never trains. Nothing is removed here.
set -u
G=/d/rang/outputs/20261128-f8; GW=/mnt/d/rang/outputs/20261128-f8; R='~/rang-data/outputs/f8-20261128'
ARMS="A0-target A-target A0-calibrator A-calibrator"
N="/c/Windows/System32/OpenSSH/ssh.exe -o BatchMode=yes -o ServerAliveInterval=30 gijs@nash.ru.ac.za"
log(){ echo "$(date +%FT%T) $*" >> $G/chain.log; }
has(){ $N "test -f $R/$1" < /dev/null; }
bad(){ log "$1 FAILED: $2"; touch $G/$1.gaveup; $N "touch $R/$1.failed; echo \"\$(date +%FT%T) $1 FAILED (glacier: $2)\" >> $R/chain.log" < /dev/null; }
get(){ # arm-class role: copy the shards listed on nash and missing (or marked bad) here
  x=$1; r=$2; K=${x#*-}; S=$G/$x/shards/$K/$r; mkdir -p $S; w=$G/$x-$r
  $N "cd $R/$x/shards/$K/$r 2>/dev/null && ls | grep -E '^.*-c[0-9]\.sha256\$' | LC_ALL=C sort && echo END" < /dev/null | tr -d '\r' > $w.side || return 1
  [ "$(tail -1 $w.side)" = END ] || return 1
  sed -i '$d' $w.side
  (cd $S && for f in $(cat $w.side); do [ -f $f ] && [ -f ${f%.sha256}.npz ] && ! grep -qx "${f%.sha256}" $w.bad 2>/dev/null || printf '%s\n%s\n' ${f%.sha256}.npz $f; done) > $w.get
  : > $w.bad
  [ -s $w.get ] || return 0
  t0=$(date +%s); $N "cd $R/$x/shards/$K/$r && ionice -c3 tar cf - -T -" < $w.get | tar xf - -C $S || { log "$x $r copy interrupted"; sed -n 's/\.npz$//p' $w.get > $w.bad; return 1; }
  log "$x $r: $(( $(wc -l < $w.get) / 2 )) shards, $(cd $S && du -cm $(grep npz $w.get) | tail -1 | cut -f1) MB in $(( $(date +%s) - t0 )) s"; }
verify(){ # arm-class: complete lists, every sha256 equal to nash's own sidecar text
  x=$1; K=${x#*-}; b=0; tot=0
  for r in train validation; do S=$G/$x/shards/$K/$r; w=$G/$x-$r; : > $w.bad
    $N "cd $R/$x/shards/$K/$r && for f in *-c[0-9].sha256; do echo \"\$(cat \$f) \${f%.sha256}\"; done; echo END" < /dev/null | tr -d '\r' > $w.sums
    [ "$(tail -1 $w.sums)" = END ] || return 1
    sed -i '$d' $w.sums
    while read -r h n; do tot=$((tot+1)); [ "$(sha256sum < $S/$n.npz 2>/dev/null | cut -c1-64)" = "$h" ] || { b=$((b+1)); echo $n >> $w.bad; }; done < $w.sums
    nw=$(wc -l < $w.sums); nh=$(ls $S | grep -c -- '-c[0-9]\.npz$'); [ "$nw" = "$nh" ] && [ "$nw" -gt 0 ] || { log "$x $r: $nh shards here, $nw on nash"; b=$((b+1)); }
  done
  log "$x: $tot shards hashed, $b bad"; [ $b = 0 ]; }
copier(){ while :; do left=0
  for x in $ARMS; do [ -f $G/$x-copy.ok ] && continue; left=1
    d=0; has $x-shards-train.done && has $x-shards-validation.done && d=1
    get $x validation && get $x train && [ $d = 1 ] && verify $x && touch $G/$x-copy.ok && log "$x copy.ok"
  done; [ $left = 0 ] && break; sleep 600; done; log "copier finished"; }
train(){ x=$1; K=${x#*-}; n=$x-train
  while :; do until python C:/Users/gijsm/Worktrees/rang/f8-flagger/research/results/f8/gpu_gate.py check > /dev/null 2>&1; do sleep 120; done; log "$n gpu start"
    (cd /c/Users/gijsm/Github/rang && MSYS_NO_PATHCONV=1 python tools/heavy_lock.py run --slots 4 --mem $([ $K = target ] && echo 40 || echo 24) -- \
      python C:/Users/gijsm/Worktrees/rang/f8-flagger/research/results/f8/gpu_gate.py exec -- python C:/Users/gijsm/.gpu/gpu_run.py run --owner rang --vram 12 --hours 3 -- \
      wsl -e bash $GW/train-a-wsl.sh $GW/$x $K) >> $G/$n.log 2>&1 < /dev/null; rc=$?
    log "$n gpu rc $rc"; [ $rc = 75 ] && { sleep 120; continue; }; [ $rc = 3 ] || break; sleep 600; done
  [ $rc = 0 ] && [ -f $G/$x/train/seed-2/train.json ] || { bad $n "trainer rc $rc"; return 1; }
  tar cf - -C $G/$x train | $N "cd $R/$x && tar xf - && test -f train/seed-2/train.json" || { bad $n "copy back"; return 1; }
  $N "touch $R/$n.done; echo \"\$(date +%FT%T) $n done (glacier GPU)\" >> $R/chain.log" < /dev/null
  touch $G/$x-gpu.done; log "$n done"; }
cat > $G/train-a-wsl.sh <<'W'
#!/bin/bash
cd /mnt/c/Users/gijsm/Worktrees/rang/f8-flagger; export PYTHONPATH=python OMP_NUM_THREADS=4 CUBLAS_WORKSPACE_CONFIG=:4096:8
export GPU_CHECK="cmd.exe /c python C:/Users/gijsm/.gpu/gpu_run.py check --owner rang --minutes 15"
exec $HOME/Build/tmp/20261119-f5-torch/bin/python examples/f8_setpool_train.py $1/shards/$2 $1/train/seed-2 --seed 2 --steps 30000 --device cuda
W
log "glacier-train-a2 start (training only; the copier of glacier-train-a.sh goes on) at $(git -C /c/Users/gijsm/Worktrees/rang/f8-flagger rev-parse --short HEAD)"
while :; do left=0
  for x in $ARMS; do { [ -f $G/$x-gpu.done ] || [ -f $G/$x-train.gaveup ]; } && continue; left=1
    [ -f $G/$x-copy.ok ] && train $x; done
  [ $left = 0 ] && break; sleep 120; done
log "glacier-train-a2 finished"
