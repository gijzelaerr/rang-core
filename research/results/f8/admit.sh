#!/bin/bash
# admit.sh SLOTS GB command...: run one F8 job in the host's lock, called inside F8's own lock
# (common.sh). It submits only when no ticket waits (a waiting UHF gate step goes first) and the
# booking fits beside everything running with 16 slots / 48 GB kept for the gate's serial chain
# (its running hold counts towards that). Disk: starts nothing, and stops the job, above 9,700 G of
# the user's quota or 800 G more than F8's run root held on 2026-12-02 (262 G with the ESO137 copy).
s=$1; m=$2; shift 2
export RANG_HEAVY_LOCK=$HOME/rang-data/locks/heavy RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320
unset RANG_HEAVY_LOCK_HELD RANG_HEAVY_LOCK_PID RANG_HEAVY_LEND_MAX
O=$HOME/rang-data/outputs/f8-20261128; L=$HOME/Github/rang/tools/heavy_lock.py
disk(){ q=$(quota -w | awk 'END{printf "%d",$2/1048576}'); u=$(du -s -B1G $O 2>/dev/null | cut -f1)
  [ "${q:-99999}" -le 9700 ] && [ "${u:-99999}" -le 1062 ] || { echo "admit: disk cap (quota use ${q} G, F8 ${u} G)"; return 1; }; }
room(){ python3 $L status --sample 1 2>/dev/null | awk -v s=$s -v m=$m '
  /^queue /{q=1} /^exclusive:/ && !/free/{q=1}
  /^shared:/{split($2,a,"/"); split($4,b,"/"); us=a[1]; um=b[1]; ok=1}
  /^ +[0-9]+ slots [0-9.]+ GB/ && /uhf-gate/{hs+=$1; hm+=$3}
  END{rs=16-hs; if(rs<0)rs=0; rm=48-hm; if(rm<0)rm=0
      exit !(ok && !q && us+s+rs<=44 && um+m+rm<=320)}'; }
disk || exit 9
exec 9> $O/lock/admit.flock
while :; do
  flock 9; if room; then break; fi; flock -u 9; sleep 120
done
disk || exit 9
setsid python3 $L run --slots $s --mem $m -- nice -n 19 ionice -c3 "$@" 9>&- &
p=$!; trap 'kill -TERM $p 2>/dev/null' TERM INT
sleep 20; flock -u 9
( while sleep 300; do kill -0 $p 2>/dev/null || exit 0; disk || { kill -TERM $p; exit 0; }; done ) 9>&- > $O/lock/disk-watch.log 2>&1 &
w=$!
wait $p; rc=$?; while kill -0 $p 2>/dev/null; do wait $p; rc=$?; done
pkill -P $w 2>/dev/null; kill $w 2>/dev/null  # the sleep too: it would keep the job group alive
exit $rc
