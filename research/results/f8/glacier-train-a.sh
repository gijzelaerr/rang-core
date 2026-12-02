#!/bin/bash
# F8 arms A and A0 on glacier's GPU (research/f8-flagger.md, section 8; host decided by the timing in
# section 10): for each arm and class, once nash's training and validation shards are done, copy the
# parts glacier lacks (SARAO, reserved LUNO) to D:/rang/outputs/20261128-f8, check every shard's
# sha256, train seed 2 in WSL under gpu_run (resumable; yields before others' bookings), copy the
# train directory back and write nash's A-CLASS-train.done; on failure .failed.
# Nothing is removed here: the shards stay on D: until the coordinator clears them.
set -u
G=/d/rang/outputs/20261128-f8; GW=/mnt/d/rang/outputs/20261128-f8; R='~/rang-data/outputs/f8-20261128'
N="/c/Windows/System32/OpenSSH/ssh.exe -o BatchMode=yes -o ServerAliveInterval=30 gijs@nash.ru.ac.za"
log(){ echo "$(date +%FT%T) $*" >> $G/chain.log; }
has(){ $N "test -f $R/$1" < /dev/null; }
bad(){ log "$1 FAILED: $2"; $N "touch $R/$1.failed; echo \"\$(date +%FT%T) $1 FAILED (glacier: $2)\" >> $R/chain.log" < /dev/null; }
one(){ a=$1; K=$2; n=$a-$K-train; S=$G/$a-$K/shards/$K
  until has $a-$K-shards-train.done && has $a-$K-shards-validation.done; do
    for x in shards-train shards-validation; do has $a-$K-$x.failed && { bad $n "upstream $x"; return 1; }; done
    sleep 600; done
  has $n.done && return 0
  mkdir -p $S; log "$n copy start"; t0=$(date +%s); : > $G/$n-train.bad; : > $G/$n-validation.bad
  for try in 1 2 3; do
    for r in train validation; do
      $N "cd $R/$a-$K/shards/$K/$r && find . -maxdepth 1 -name '*-c[0-9].npz' -o -maxdepth 1 -name '*-c[0-9].sha256' | sed 's#^\./##' | LC_ALL=C sort" < /dev/null | tr -d '\r' > $G/$n-$r.want
      (cd $S/$r && ls | LC_ALL=C sort) > $G/$n-$r.have
      LC_ALL=C comm -23 $G/$n-$r.want $G/$n-$r.have > $G/$n-$r.get
      [ -f $G/$n-$r.bad ] && cat $G/$n-$r.bad >> $G/$n-$r.get
      [ -s $G/$n-$r.get ] && $N "cd $R/$a-$K/shards/$K/$r && ionice -c3 tar cf - -T -" < $G/$n-$r.get | tar xf - -C $S/$r
    done
    # every wanted shard present and equal to its sidecar; a bad one is copied again
    b=0; for r in train validation; do : > $G/$n-$r.bad; while read -r f; do case $f in *.npz) w=$(tr -d '\r\n ' < $S/$r/${f%.npz}.sha256 2>/dev/null); h=$(sha256sum < $S/$r/$f 2>/dev/null | cut -c1-64)
      [ -n "$w" ] && [ "$w" = "$h" ] || { b=$((b+1)); printf '%s
%s
' $f ${f%.npz}.sha256 >> $G/$n-$r.bad; };; esac; done < $G/$n-$r.want; done
    log "$n copy try $try: $b bad, $(( $(date +%s) - t0 )) s"; [ $b = 0 ] && break
  done
  [ $b = 0 ] || { bad $n "copy"; return 1; }
  [ "$(wc -l < $G/$n-train.want)" -gt 0 ] || { bad $n "no shards listed"; return 1; }
  while :; do
    log "$n train start"
    (cd /c/Users/gijsm/Github/rang && MSYS_NO_PATHCONV=1 python tools/heavy_lock.py run --slots 4 --mem 24 -- \
      python C:/Users/gijsm/.gpu/gpu_run.py run --owner rang --vram 12 --hours 3 -- \
      wsl -e bash $GW/train-a-wsl.sh $GW/$a-$K $K) >> $G/$n.log 2>&1 < /dev/null; rc=$?
    log "$n train rc $rc"; [ $rc = 3 ] && { sleep 600; continue; }; break
  done
  [ $rc = 0 ] && [ -f $G/$a-$K/train/seed-2/train.json ] || { bad $n "trainer rc $rc"; return 1; }
  tar cf - -C $G/$a-$K train | $N "cd $R/$a-$K && tar xf - && test -f train/seed-2/train.json" || { bad $n "copy back"; return 1; }
  $N "touch $R/$n.done; echo \"\$(date +%FT%T) $n done (glacier GPU)\" >> $R/chain.log" < /dev/null
  log "$n done"; }
cat > $G/train-a-wsl.sh <<'W'
#!/bin/bash
cd /mnt/c/Users/gijsm/Worktrees/rang/f8-flagger; export PYTHONPATH=python OMP_NUM_THREADS=4 CUBLAS_WORKSPACE_CONFIG=:4096:8
export GPU_CHECK="cmd.exe /c python C:/Users/gijsm/.gpu/gpu_run.py check --owner rang --minutes 15"
exec $HOME/Build/tmp/20261119-f5-torch/bin/python examples/f8_setpool_train.py $1/shards/$2 $1/train/seed-2 --seed 2 --steps 30000 --device cuda
W
for x in "A target" "A0 target" "A0 calibrator" "A calibrator"; do one $x; done
log "glacier-train-a finished"
