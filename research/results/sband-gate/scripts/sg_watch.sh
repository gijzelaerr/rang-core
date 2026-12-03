#!/bin/bash
# SPDX-License-Identifier: MIT
# sg_watch.sh PID R TAG: watches one chain started by sg_start.sh. Writes
# $R/ALERT and $RR/ALERT-TAG when the chain's process is gone and $R/OK does not
# exist (also after kill -9 of the chain's shell), a STALE line (once per step)
# when a step has no END after STALE_H hours (default 96, S0's run is 1-2 days; a queue wait counts),
# and a QUOTA line when the headroom is within 100 GiB of E2_MIN_QUOTA_GIB.
# $R/watch.heartbeat shows the watcher itself is alive. Stops nothing.
source "$(dirname "$0")/sg_env.sh"
pid=$1
R=$2
tag=$3
STALE_H=${STALE_H:-96}
said=""
saidq=0
alert() { echo "$(date -Is) $tag $*" | tee -a "$R/ALERT" >> "$RR/ALERT-$tag"; }
while kill -0 "$pid" 2> /dev/null; do
  date -Is > "$R/watch.heartbeat"
  last=$(tail -n 1 "$R/chain-steps.log" 2> /dev/null)
  if [[ $last == *" START "* ]] && [ "$last" != "$said" ]; then
    age=$(($(date +%s) - $(date -d "${last%% *}" +%s)))
    [ "$age" -gt $((STALE_H * 3600)) ] && { alert "STALE: no END for $((age / 3600)) h: $last"; said=$last; }
  fi
  room=$(quota -w -u -f /home 2> /dev/null | awk '$1 ~ /^\// {printf "%d", ($4 - $2) / 1048576}')
  if [ -n "$room" ] && [ "$room" -lt $((${E2_MIN_QUOTA_GIB%.*} + 100)) ] && [ $saidq = 0 ]; then
    alert "QUOTA: $room GiB left"
    saidq=1
  fi
  sleep "${WATCH_S:-60}"
done
sleep 5
[ -e "$R/OK" ] || alert "chain process $pid is gone without an OK file; last: $(tail -n 1 "$R/chain-steps.log" 2> /dev/null)"
