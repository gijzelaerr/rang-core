#!/bin/bash
# F8: S-calibrator's release on glacier (the coordinator, 2026-12-06 22:00): once nash's S-calibrator train shards are
# done, send them with zcopy.sh (zstd stream; glacier-train-cal.sh's own fetch is plain tar at 3-4 MB/s), then remove
# S-calibrator-train.gaveup and start glacier-train-cal.sh through run-driver.sh with gate-looker.sh beside it. The
# driver re-hashes every shard against nash's sidecars and trains S as for B (--balance-real, B's validation shards).
set -u
G=/d/rang/outputs/20261128-f8; R='~/rang-data/outputs/f8-20261128'; F=C:/Users/gijsm/Worktrees/rang/f8-flagger/research/results/f8
N="/c/Windows/System32/OpenSSH/ssh.exe -o BatchMode=yes -o ServerAliveInterval=30 gijs@nash.ru.ac.za"
log(){ echo "$(date +%FT%T) $*" >> $G/chain-cal.log; }
log "s-release start at $(git -C /c/Users/gijsm/Worktrees/rang/f8-flagger rev-parse --short HEAD)"
until $N "test -f $R/S-calibrator-shards-train.done" < /dev/null; do
  $N "test -f $R/S-calibrator-shards-train.failed" < /dev/null && { log "s-release: S shards failed on nash, stop"; exit 1; }; sleep 300; done
bash $F/zcopy.sh S-calibrator train || log "s-release: zcopy rc $? (the driver's fetch sends the rest)"
touch $G/S-calibrator-set.started  # copy done and space-checked by zcopy: the driver's 150 + 170 GB check is for a copy not yet made
rm -f $G/S-calibrator-train.gaveup; log "s-release: S-calibrator-train.gaveup removed"
nohup bash $G/run-driver.sh glacier-train-cal > /dev/null 2>&1 < /dev/null &
sleep 5  # the looker ends at once if it sees no run-driver.sh
nohup bash $G/gate-looker.sh > /dev/null 2>&1 < /dev/null &
 log "s-release: glacier-train-cal and gate-looker started"
