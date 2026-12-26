#!/bin/bash
# SPDX-License-Identifier: MIT
# pending-682-2a-nash (research/pending-682-2a-nash.md), nash. Waits for r667's DONE, builds B
# (f0d0b3ca) and P (this checkout's HEAD), then B1 P1 P2 B2 B3 P3 of one gemclean -predict each on a
# fresh copy of the UHF K MS, exclusive. Deletes only each run's own MS copy, after its hashes.
#   setsid nohup nice -n 19 ionice -c3 bash p2a.sh < /dev/null > /dev/null 2>&1 &
set -u
T=/home/gijs/rang-data/outputs/20261227-p2a
SRC=/home/gijs/rang-data/outputs/20261226-r3m/uhf
mkdir -p "$T/logs"
LOG=$T/chain.log
LOCK="python3 /home/gijs/Github/rang/tools/heavy_lock.py run"
NI="nice -n 19 ionice -c3"
PY=/home/gijs/rang-data/outputs/20261214-caracal-compare-S0/venv/bin/python
SPEED=/home/gijs/Worktrees/rang/speed-main-vs-070/research/results/speed-main-vs-070
HERE=$(cd "$(dirname "$0")" && pwd)
P=$(git -C "$HERE" rev-parse HEAD)
B=f0d0b3ca
NODE1=$(seq -s, 5 2 35)
log() { echo "$(date -Is) $*" >> "$LOG"; }
why="chain exited before its end"
trap 'echo "$(date -Is) $why" >> "$T/DONE"' EXIT
log "P2A-START harness $P"
until grep -q "CHAIN-DONE\|STOPPED\|exited before" /home/gijs/rang-data/outputs/20261226-r667/DONE 2>/dev/null; do sleep 300; done
log "r667 done: $(tail -1 /home/gijs/rang-data/outputs/20261226-r667/DONE)"
git -C /home/gijs/Github/rang fetch -q origin >> "$T/logs/fetch.log" 2>&1
for a in B P; do
  c=$B; [ $a = P ] && c=$P
  $LOCK --slots 16 --mem 24 -- timeout 5400 $NI env SPEED_T="$T" $PY -I -c \
    "import sys; sys.path.insert(0, '$SPEED'); import speed; speed.build('$a', '$c')" >> "$T/logs/build-$a.log" 2>&1 \
    || { why="STOPPED: build $a failed"; exit 1; }
done
log "built B $(grep -o '"commit": "[0-9a-f]*' "$T/venv-B/BUILD") P $(grep -o '"commit": "[0-9a-f]*' "$T/venv-P/BUILD")"
quota_ok() { local u; u=$(quota -w | awk '/^\//{print int($2/1048576)}'); [ $((u + 60)) -le 9500 ] || { log "QUOTA $u G"; return 1; }; }
for n in B1 P1 P2 B2 B3 P3; do
  a=${n:0:1}; d=$T/$n
  [ -f "$d/result.json" ] && continue
  quota_ok || { why="STOPPED: quota"; exit 1; }
  [ -e "$d" ] && mv "$d" "$d.failed-$(date +%s)"
  mkdir -p "$d/model"
  cp "$SRC"/R-1/selfcal/selfcal/ILTJ153010/round-2/image-*-model.fits "$d/model/"
  cp -a "$SRC/K/target-flagged.ms" "$d/run.ms" && sync -f "$d/run.ms"
  log "start $n"
  $LOCK -- $NI bash -c "find '$d/run.ms' '$T/venv-$a' -type f -print0 | xargs -0 cat > /dev/null; \
    /usr/bin/time -v -o '$d/time.txt' numactl --physcpubind=$NODE1 --membind=1 '$T/venv-$a/bin/gemclean' -predict \
    -name '$d/model/image' -size 4096 4096 -scale 2asec -channels-out 3 -field 0 -j 16 \
    -wgridder-accuracy 0.0001 -padding 1.3 '$d/run.ms' > '$d/gemclean.log' 2>&1"
  rc=$?
  log "end $n rc=$rc"
  $PY -I "$HERE/hash.py" "$d/run.ms" "$d" "$rc" >> "$T/logs/hash.log" 2>&1
  # this run's own MS copy, once its hashes are saved
  [ -f "$d/hashes.json" ] && rm -r -- "$T/$n/run.ms"
done
$PY -I "$HERE/hash.py" score "$T" > "$T/score.out" 2>&1; log "score rc=$?"
why="CHAIN-DONE: p2a finished"
