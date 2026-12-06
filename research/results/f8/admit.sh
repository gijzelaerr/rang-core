#!/bin/bash
# admit.sh SLOTS GB command...: run one F8 job in the host's lock, called inside F8's own lock
# (common.sh). It submits only when no ticket waits (a waiting UHF gate step goes first) and the
# booking fits beside everything running with 16 slots / 48 GB kept for the gate's serial chain
# (its running hold counts towards that). Disk: starts nothing, and stops the job, above 9,100 G of
# the user's quota (9,700 until 2026-12-03, 9,400 until 2026-12-04) or 800 G more than F8's run root held on 2026-12-02 (262 G with the ESO137 copy).
# e2n-3c's arms start only with their own slots and headroom free: F8 starts nothing while one of them
# waits and could start now (process alive, status fresh); a dead or finished e2n-3c blocks nothing.
# F8_RETRY=1: no room is exit 75 (the caller queues again) instead of waiting here inside F8's lock.
# $O/rebook ("NAME GB" lines) replaces a queued job's memory booking by a measured one, read each time.
s=$1; m=$2; shift 2
export RANG_HEAVY_LOCK=$HOME/rang-data/locks/heavy RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320
unset RANG_HEAVY_LOCK_HELD RANG_HEAVY_LOCK_PID RANG_HEAVY_LEND_MAX
O=${F8_O:-$HOME/rang-data/outputs/f8-20261128}; L=$HOME/Github/rang/tools/heavy_lock.py
disk(){ q=$(quota -w | awk 'END{printf "%d",$2/1048576}'); u=$(du -s -B1G $O 2>/dev/null | cut -f1)
  [ "${q:-99999}" -le 9100 ] && [ "${u:-99999}" -le 1062 ] || { echo "admit: disk cap (quota use ${q} G, F8 ${u} G)"; return 1; }; }
E3=${E3C_STATUS:-$HOME/rang-data/outputs/20261129-e2n-3c/status.md}; E3P=${E3C_PATTERN:-"^bash research/results/gate3c-e2n/scripts/e3c.sh"}
e3need(){ # "slots GB" e2n-3c needs free to start its waiting arm, or nothing
  pgrep -f "$E3P" > /dev/null || return 0
  [ -f "$E3" ] && [ $(( $(date +%s) - $(stat -c %Y "$E3") )) -lt 900 ] || return 0
  sed -nE 's/^- waiting for headroom: ([0-9]+) slots, ([0-9]+) GB \(\+([0-9]+) slots, \+([0-9]+) GB.*/\1 \2 \3 \4/p' "$E3" | awk '{print $1+$3, $2+$4; exit}'; }
jobname=${F8_JOB:-$(echo "$*" | sed -nE 's#.* -o [^ ]*/([^/ ]+)\.time .*#\1#p')}
# Trained elsewhere (2026-12-03): with $O/NAME.external the job never starts here; it ends well when the
# GPU driver has put the weights back and written NAME.gpu-done, and fails on NAME.gpu-failed.
external(){ [ -n "$F8_RETRY" ] && [ -f $O/$jobname.external ] || return 0
  [ -f $O/$jobname.gpu-done ] && [ -f $O/${jobname%-train}/train/seed-2/weights.npz ] && { echo "trained on glacier"; exit 0; }
  [ -f $O/$jobname.gpu-failed ] && { echo "GPU training failed"; exit 1; }
  exit 75; }
# A step run ahead of the chain by now.sh (2026-12-03): while NAME.outside stands the chain's own submitted
# job does not run (75, it queues again), and once NAME.done exists it ends well without running.
# Callers without F8_RETRY (screens-r.sh, an old job()) wait for the claimed step instead of returning 75,
# which they would count as a failure. F8_NOW marks the runner that holds the claim.
claimed(){ [ -n "$F8_NOW" ] && return 0
  [ -f $O/$jobname.done ] && { echo "done already, not run again"; exit 0; }
  [ -f $O/$jobname.outside ] || return 0
  [ -n "$F8_RETRY" ] && exit 75
  while [ -f $O/$jobname.outside ] && [ ! -f $O/$jobname.done ]; do sleep ${F8_POLL:-60}; done
  [ -f $O/$jobname.done ] && { echo "done already, not run again"; exit 0; }; return 0; }
# tau and screens are the exception to one F8 job at a time (the coordinator, 2026-12-03)
brief(){ [[ $jobname =~ ^[A-Z0-9]+-(target|calibrator)-(tau|screen-.*)$ ]] && [ $m -le 48 ]; }
# Critical priority for tau and screens (the coordinator, 2026-12-06: F8 is on v0.6.0's critical path; these steps
# take 8-11 min): a brief step is submitted at once with --priority critical (served before every normal ticket, never
# preempting) and waits in the host lock, instead of waiting here for an empty queue. Booking, nice 19 and ionice -c3
# are unchanged; F8's own cap (capped) still holds. F8_CRITICAL=0 gives the old path.
crit(){ [ "${F8_CRITICAL:-1}" = 1 ] && { brief || [ "$jobname" = S-calibrator-shards-train ]; }; }
# The coordinator, 2026-12-06 23:40: S-calibrator's train shards book critical too (8 slots / 64 GB, about 4 h), and the
# reserve kept for the UHF gate's serial chain (16 slots / 48 GB when none of its jobs holds the lock) is dropped: no gate
# job runs or is planned before v0.6.0. F8_UHF_SLOTS / F8_UHF_GB give the old reserve (the tests pin 16 / 48).
US=${F8_UHF_SLOTS:-0}; UM=${F8_UHF_GB:-0}
# every path: F8's holds in the host lock, with this one, stay within 16 slots and 220 GB
capped(){ lockstatus | awk -v s=$s -v m=$m '/^ +[0-9]+ slots [0-9.]+ GB/ && /f8-20261128/{fs+=$1; fm+=$3} END{exit !(fs+s<=16 && fm+m<=220)}'; }
# Order of the shard jobs (the coordinator, 2026-12-03): a begun, unfinished job earlier in the list goes
# first; P's calibrators wait for $O/allow-P-calibrator (after S0).
SHARDS="A0-target A-target S-target P-target A0-calibrator A-calibrator B-calibrator S-calibrator P-calibrator"
turn(){ case $jobname in *-shards-train) ;; *) return 0;; esac
  [ -n "$F8_NOW" ] && [ -f $O/$jobname.outside ] && return 0  # run out of order on the coordinator's word, claimed
  [ "$jobname" = P-calibrator-shards-train ] && [ ! -f $O/allow-P-calibrator ] && return 1
  for x in $SHARDS; do n=$x-shards-train; [ $n = "$jobname" ] && return 0
    [ -f $O/$n.begun ] && [ ! -f $O/$n.done ] && [ ! -f $O/$n.failed ] && return 1; done; return 0; }
rebook(){ x=$(awk -v n="$jobname" '$1==n{print $2}' $O/rebook 2>/dev/null | tail -1); [ -n "$x" ] && m=$x; return 0; }
lockstatus(){ if [ -n "$LOCK_STATUS" ]; then cat "$LOCK_STATUS"; else python3 $L status --sample 1 2>/dev/null; fi; }
room(){ read -r es em < <(e3need); lockstatus | awk -v es=${es:-0} -v em=${em:-0} -v s=$s -v m=$m -v US=$US -v UM=$UM '
  /^queue /{q=1} /^exclusive:/ && !/free/{q=1}
  /^shared:/{split($2,a,"/"); split($4,b,"/"); us=a[1]; um=b[1]; ok=1}
  /^ +[0-9]+ slots [0-9.]+ GB/ && /uhf-gate/{hs+=$1; hm+=$3}
  END{rs=US-hs; if(rs<0)rs=0; rm=UM-hm; if(rm<0)rm=0
      if (es>0 && 44-us>=es && 320-um>=em) exit 1
      exit !(ok && !q && us+s+rs<=44 && um+m+rm<=320)}'; }
# Lent CPU (2026-12-03, the coordinator): a job on the list below may also start on slots the lock would
# lend now (borrow.py asks the lock itself), when its memory fits, e2n-3c could not start anyway, no
# ticket waits and the UHF gate holds its 16 slots. Only jobs of at most 48 GB that end in about 2 h:
# F7 calibrator validation shards 4,535 s, tau 582 s, screens 78-99 s; target train shards of B and S about
# 1 h, A0 about 1.7 h (scaled from the loader test and the validation shards; not measured whole).
short(){ [ $m -le 48 ] && [[ $jobname =~ ^((B|S|A0)-target-shards-train|B-calibrator-shards-validation|[A-Z0-9]+-(target|calibrator)-(tau|screen-.*))$ ]]; }
lentroom(){ short || return 1; read -r es em < <(e3need); lockstatus | awk -v es=${es:-0} -v em=${em:-0} -v m=$m -v br=$(brief && echo 1 || echo 0) -v US=$US -v UM=$UM '
  /^queue /{q=1} /^exclusive:/ && !/free/{q=1}
  /^shared:/{split($2,a,"/"); split($4,b,"/"); us=a[1]; um=b[1]; ok=1}
  /^ +[0-9]+ slots [0-9.]+ GB/ && /uhf-gate/{hs+=$1; hm+=$3}
  END{rm=UM-hm; if(rm<0)rm=0
      if (es>0 && 44-us>=es && 320-um>=em) exit 1
      exit !(ok && !q && (hs>=US || br) && um+m+rm<=320)}' || return 1
  ${BORROW:-python3 $(dirname $0)/borrow.py} $s $m > /dev/null 2>&1; }
# Smaller reserve for the UHF gate's H chain (2026-12-03, the coordinator): 8 slots until its `restore`
# step is done (its own marker H/R/done/restore; done/ unreadable or empty: 16), 16 after; its next
# steps book at most 8 slots until then. 64 GB stays for them (restore 8, TRI_MEM 64). Only the short
# list and A-target's train shards, one F8 job in the host lock at a time, A0-target then A-target first.
HD=${H_DONE:-$HOME/rang-data/outputs/uhf-gate-20261126/H/R/done}
hreserve(){ [ -r "$HD" ] && [ -n "$(ls -A "$HD" 2>/dev/null)" ] || { echo 16; return; }; [ -e "$HD/restore" ] && echo 16 || echo 8; }
first(){ for x in A0-target-shards-train A-target-shards-train; do [ "$jobname" = $x ] && return 0
    [ -f $O/$x.done ] || [ -f $O/$x.failed ] || return 1; done; return 0; }
smallroom(){ short || { [ "$jobname" = A-target-shards-train ] && [ $m -le 48 ]; } || return 1
  [ "$(hreserve)" = 8 ] && { brief || first; } || return 1
  read -r es em < <(e3need); lockstatus | awk -v es=${es:-0} -v em=${em:-0} -v s=$s -v m=$m -v br=$(brief && echo 1 || echo 0) '
  /^queue /{q=1} /^exclusive:/ && !/free/{q=1}
  /^shared:/{split($2,a,"/"); split($4,b,"/"); us=a[1]; um=b[1]; ok=1}
  /^ +[0-9]+ slots [0-9.]+ GB/ && /uhf-gate/{hs+=$1; hm+=$3}
  /^ +[0-9]+ slots [0-9.]+ GB/ && /f8-20261128/{f8=1}
  END{rs=8-hs; if(rs<0)rs=0; rm=64-hm; if(rm<0)rm=0
      if ((f8 && !br) || (es>0 && 44-us>=es && 320-um>=em)) exit 1
      exit !(ok && !q && us+s+rs<=44 && um+m+rm<=320)}'; }
external; claimed; rebook; [ "$1" = --crit-test ] && { crit && turn && capped; exit $?; }
[ "$1" = --room-test ] && { turn && capped || exit 1; room || lentroom || smallroom; exit $?; }
disk || exit 9
if crit; then
  until turn && capped; do sleep 120; done
  setsid python3 $L run --priority critical --slots $s --mem $m -- nice -n 19 ionice -c3 "$@" &
  p=$!; trap 'kill -TERM $p 2>/dev/null' TERM INT
  echo "$(date +%FT%T) $jobname submitted at critical priority (pid $p)" >> $O/chain.log
else
exec 9> $O/lock/admit.flock
while :; do
  rebook; flock 9
  if turn && capped && { room || lentroom || smallroom; }; then
    disk || exit 9
    setsid python3 $L run --slots $s --mem $m -- nice -n 19 ionice -c3 "$@" 9>&- &
    p=$!; trap 'kill -TERM $p 2>/dev/null' TERM INT
    # no ticket of F8's stays in the host lock: not started after 90 s (the state changed) is withdrawn
    for i in $(seq 45); do sleep 2; pgrep -P $p > /dev/null && break; kill -0 $p 2>/dev/null || break; done
    if pgrep -P $p > /dev/null || ! kill -0 $p 2>/dev/null; then 
      c=$(pgrep -P $p | head -1); [ -n "$c" ] && echo "$(date +%FT%T) $jobname running (pid $c)" >> $O/chain.log  # a process exists
      sleep 10; flock -u 9; break; fi
    kill -TERM $p; wait $p
  fi
  flock -u 9; [ -n "$F8_RETRY" ] && exit 75; sleep 120
done
fi
( while sleep 300; do kill -0 $p 2>/dev/null || exit 0; disk || { kill -TERM $p; exit 0; }; done ) 9>&- > $O/lock/disk-watch.log 2>&1 &
w=$!
wait $p; rc=$?; while kill -0 $p 2>/dev/null; do wait $p; rc=$?; done
pkill -P $w 2>/dev/null; kill $w 2>/dev/null  # the sleep too: it would keep the job group alive
exit $rc
