#!/bin/bash
# SPDX-License-Identifier: MIT
# sg_a1_poll.sh: the A1 rerun of S0, then of S1 after S0 wrote OK. Every 10 minutes it
# tries sg_a1_rerun.sh, which refuses (rc 7) while the lock has no room or anything waits;
# it holds nothing itself. Gives up after 12 hours. Ends with $RR/a1-rerun/POLL-OK or
# POLL-ALERT; each block has its own OK and ALERT beside.
#   bash sg_a1_poll.sh
here=$(cd "$(dirname "$0")" && pwd)
export RR=${RR:-$HOME/rang-data/outputs/20261202-sband-run}
A=$RR/a1-rerun
mkdir -p "$A"
rm -f "$A/POLL-OK" "$A/POLL-ALERT"
ok=0
trap '[ $ok = 1 ] && date -Is > "$A/POLL-OK" || echo "$(date -Is) poller ended" > "$A/POLL-ALERT"' EXIT
trap 'exit 143' TERM INT HUP
end=$(($(date +%s) + ${POLL_H:-12} * 3600))
for b in S0 S1; do
  while :; do
    SG_BLOCK=$b bash "$here/sg_a1_rerun.sh"
    rc=$?
    [ "$rc" = 0 ] && break
    [ "$rc" = 7 ] || { echo "$b rc=$rc: stop"; exit 1; }
    [ "$(date +%s)" -lt "$end" ] || { echo "no room in time: stop"; exit 1; }
    sleep "${POLL_S:-600}"
  done
  for _ in $(seq 1 360); do
    [ -e "$A/$b/RH/OK" ] || [ -e "$A/$b/RH/ALERT" ] && break
    sleep 10
  done
  [ -e "$A/$b/RH/OK" ] || { echo "$b did not write OK"; exit 1; }
done
ok=1
