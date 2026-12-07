#!/bin/bash
# F8 calibrator training of arms B, C, S and P on glacier's GPU (research/f8-flagger.md, entry of 2026-12-03),
# beside glacier-train-a.sh (A, A0): for each arm, once nash's shard jobs are done, copy the shards D:
# lacks, hash every one against nash's sidecar, train seed 2 in WSL under gpu_run.py with the arguments
# val-bsp.sh / val-ac.sh use (only the device differs), copy the train directory back and write nash's
# ARM-calibrator-train.gpu-done (admit.sh reads it), or .gpu-failed. B's shards serve C; S and P take B's
# validation shards. One F8 GPU job in glacier's lock at a time. Nothing is removed or killed.
set -u
export F8_GATE_CRITICAL=1  # the coordinator, 2026-12-06: critical priority (v0.6.0 critical path); see gpu_gate.py
SBAND=${SBAND:-0}  # GB on D: reserved for S-band data: 180 on 2026-12-03, 0 since the coordinator's 2026-12-04 10:23 ruling (S band's data is on D:)
G=/d/rang/outputs/20261128-f8; GW=/mnt/d/rang/outputs/20261128-f8; R='~/rang-data/outputs/f8-20261128'
N="/c/Windows/System32/OpenSSH/ssh.exe -o BatchMode=yes -o ServerAliveInterval=30 gijs@nash.ru.ac.za"
log(){ echo "$(date +%FT%T) $*" >> $G/chain-cal.log; }
has(){ $N "test -f $R/$1" < /dev/null; }
bad(){ log "$1 FAILED: $2"; touch $G/$1.gaveup; $N "touch $R/$1.gpu-failed; echo \"\$(date +%FT%T) $1 FAILED (glacier: $2)\" >> $R/chain.log" < /dev/null; }
free(){ [ "$(df -BG --output=avail /d | tail -1 | tr -dc 0-9)" -gt $((150 + SBAND + $1)) ]; }
fetch(){ # arm role (train, train-twins, validation): missing or bad shards, then every hash; 0 when complete
  x=$1-calibrator; r=$2; S=$G/$x/shards/calibrator/$r; w=$G/$x-$r; mkdir -p $S; : > $w.bad
  for try in 1 2 3; do
    $N "cd $R/$x/shards/calibrator/$r && for f in *.sha256; do echo \"\$(cat \$f) \${f%.sha256}\"; done; echo END" < /dev/null | tr -d '\r' > $w.sums
    [ "$(tail -1 $w.sums)" = END ] || { sleep 60; continue; }
    sed -i '$d' $w.sums; : > $w.get; b=0
    while read -r h n; do [ "$(sha256sum < $S/$n.npz 2>/dev/null | cut -c1-64)" = "$h" ] || { b=$((b+1)); printf '%s.npz\n%s.sha256\n' $n $n >> $w.get; }; done < $w.sums
    nh=$(ls $S | grep -c '\.npz$'); nw=$(wc -l < $w.sums)
    log "$x $r try $try: $nw shards on nash, $b missing or different here"
    [ $b = 0 ] && { [ "$nw" = "$nh" ] && [ "$nw" -gt 0 ] && return 0; log "$x $r: $nh files here"; return 1; }
    t0=$(date +%s); $N "cd $R/$x/shards/calibrator/$r && ionice -c3 tar cf - -T -" < $w.get | tar xf - -C $S
    log "$x $r: copied $(( $(wc -l < $w.get) / 2 )) in $(( $(date +%s) - t0 )) s"
  done; return 1; }
train(){ a=$1; sh=$2; extra=$3; n=$a-calibrator-train
  while :; do
    until python C:/Users/gijsm/Worktrees/rang/f8-flagger/research/results/f8/gpu_gate.py check > /dev/null 2>&1; do sleep 120; done
    log "$n gpu start"
    (cd /c/Users/gijsm/Github/rang && MSYS_NO_PATHCONV=1 python tools/heavy_lock.py run --slots 4 --mem 44 --priority critical -- \
      python C:/Users/gijsm/Worktrees/rang/f8-flagger/research/results/f8/gpu_gate.py exec -- python C:/Users/gijsm/.gpu/gpu_run.py run --owner rang --vram 12 --hours 3 -- \
      wsl -e bash $GW/train-cal-wsl.sh $GW/$sh/shards/calibrator $GW/$a-calibrator/train/seed-2 $extra) >> $G/$n.log 2>&1 < /dev/null; rc=$?
    log "$n gpu rc $rc"; [ $rc = 75 ] && { sleep 120; continue; }; [ $rc = 3 ] || break; sleep 600; done
  [ $rc = 0 ] && [ -f $G/$a-calibrator/train/seed-2/weights.npz ] && [ -f $G/$a-calibrator/train/seed-2/train.json ] || { bad $n "trainer rc $rc"; return 1; }
  tar cf - -C $G/$a-calibrator train | $N "cd $R/$a-calibrator && tar xf - && test -f train/seed-2/weights.npz" || { bad $n "copy back"; return 1; }
  $N "touch $R/$n.gpu-done; echo \"\$(date +%FT%T) $n trained on glacier GPU, weights back\" >> $R/chain.log" < /dev/null
  touch $G/$n.gpu-ok; log "$n done"; }
one(){ a=$1; n=$a-calibrator-train; src=$a; case $a in C) src=B;; esac
  has $src-calibrator-shards-train.done && has B-calibrator-shards-validation.done || return 0
  case $a in P) need=320;; B|S) need=170;; *) need=20;; esac  # copy sizes with room to spare
  [ $a = C ] || [ -f $G/$a-calibrator-set.started ] || free $need || { log "$n: less than 150 + $SBAND + $need GB free on D:, waiting"; return 0; }
  touch $G/$a-calibrator-set.started
  fetch $src train || return 0; [ $a = P ] && { fetch P train-twins || return 0; }
  fetch B validation || return 0
  case $a in S|P) [ -d $G/$a-calibrator/shards/calibrator/validation ] || cp -al $G/B-calibrator/shards/calibrator/validation $G/$a-calibrator/shards/calibrator/validation;; esac
  case $a in B|S) X="--balance-real";; C) X="--balance-real --hidden 12";; P) X="--balance-real --pairs";; esac
  train $a $src-calibrator "$X"; }
cat > $G/train-cal-wsl.sh <<'W'
#!/bin/bash
cd /mnt/c/Users/gijsm/Worktrees/rang/f8-flagger; export PYTHONPATH=python OMP_NUM_THREADS=4 CUBLAS_WORKSPACE_CONFIG=:4096:8
export GPU_CHECK="cmd.exe /c python C:/Users/gijsm/.gpu/gpu_run.py check --owner rang --minutes 15"
s=$1; o=$2; shift 2; mkdir -p "$o"
exec $HOME/Build/tmp/20261119-f5-torch/bin/python examples/f5_train.py "$s" "$o" --seed 2 --steps 30000 --device cuda "$@"
W
log "glacier-train-cal start at $(git -C /c/Users/gijsm/Worktrees/rang/f8-flagger rev-parse --short HEAD)"
while :; do left=0
  for a in B C S P; do { [ -f $G/$a-calibrator-train.gpu-ok ] || [ -f $G/$a-calibrator-train.gaveup ]; } && continue; left=1; one $a; done
  [ $left = 0 ] && break; sleep 600; done
log "glacier-train-cal finished"
