#!/bin/bash
# F8: P-calibrator trained first on glacier's GPU (the coordinator, 2026-12-04: its zstd copy ends hours before B's plain
# one). glacier-train-cal.sh holds P by P-calibrator-train.gaveup, so P trains here only. Waits for zcopy.sh to have sent
# P's train and train-twins shards, sends B's validation shards (P's validation, as on nash) the same way, checks every
# hash once more, then trains as glacier-train-cal.sh would (same command, gate, 44 GB) and writes nash's marker.
set -u
export F8_GATE_CRITICAL=1  # the coordinator, 2026-12-06: critical priority (v0.6.0 critical path); see gpu_gate.py
G=/d/rang/outputs/20261128-f8; GW=/mnt/d/rang/outputs/20261128-f8; R='~/rang-data/outputs/f8-20261128'
N="/c/Windows/System32/OpenSSH/ssh.exe -o BatchMode=yes -o ServerAliveInterval=30 gijs@nash.ru.ac.za"
F=C:/Users/gijsm/Worktrees/rang/f8-flagger/research/results/f8
log(){ echo "$(date +%FT%T) $*" >> $G/chain-cal.log; }
bad(){ log "$1 FAILED: $2"; touch $G/$1.gaveup-p; $N "touch $R/$1.gpu-failed; echo \"\$(date +%FT%T) $1 FAILED (glacier: $2)\" >> $R/chain.log" < /dev/null; }
check(){ # x role: every shard here equal to nash's sidecar, and as many as on nash
  x=$1; r=$2; S=$G/$x/shards/calibrator/$r
  $N "cd $R/$x/shards/calibrator/$r && for f in *.sha256; do echo \"\$(cat \$f) \${f%.sha256}\"; done; echo END" < /dev/null | tr -d '' > $G/$x-$r.pcheck
  [ "$(tail -1 $G/$x-$r.pcheck)" = END ] || return 1; sed -i '$d' $G/$x-$r.pcheck
  n=0; while read -r h f; do [ "$(sha256sum < $S/$f.npz 2>/dev/null | cut -c1-64)" = "$h" ] || n=$((n+1)); done < $G/$x-$r.pcheck
  [ $n = 0 ] && [ "$(wc -l < $G/$x-$r.pcheck)" = "$(ls $S | grep -c '\.npz$')" ] && log "$x $r: $(wc -l < $G/$x-$r.pcheck) shards hashed, 0 bad" && return 0
  log "$x $r: $n bad or missing"; return 1; }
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

log "glacier-train-p start at $(git -C /c/Users/gijsm/Worktrees/rang/f8-flagger rev-parse --short HEAD)"
while pgrep -f "zcopy.sh P-calibrator" > /dev/null 2>&1 || ps -ef | grep -q "[z]copy.sh P-calibrator"; do sleep 300; done
bash $F/zcopy.sh B-calibrator validation
for t in 1 2; do check P-calibrator train && check P-calibrator train-twins && check B-calibrator validation && break
  [ $t = 2 ] && { bad P-calibrator-train "set incomplete after zcopy"; exit 1; }
  bash $F/zcopy.sh P-calibrator train train-twins; bash $F/zcopy.sh B-calibrator validation; done
[ -d $G/P-calibrator/shards/calibrator/validation ] || cp -al $G/B-calibrator/shards/calibrator/validation $G/P-calibrator/shards/calibrator/validation
train P P-calibrator "--balance-real --pairs"
log "glacier-train-p finished"
