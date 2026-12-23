#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Section 10 on nash. Waits (bounded) for the 3.8 build, the setup and the cpu-430 chain; smokes
# 3.8 in a shared hold; runs inner.sh in ONE exclusive hold; writes $W/DONE when that hold ends,
# or on any earlier exit (another task's #633 step 1 waits for it); then scores in one shared hold.
#   setsid nohup bash chain.sh >> $W/chain.log 2>&1 < /dev/null &
set -uo pipefail
H=$(cd "$(dirname "$0")" && pwd)
. "$H/env.sh"
log() { echo "$(date --iso-8601=seconds) $*"; }
done_marker() { [ -e "$W/DONE" ] || { date --iso-8601=seconds > "$W/DONE"; echo "$1" >> "$W/DONE"; log "DONE written ($1)"; }; }
trap 'rc=$?; done_marker "chain exit rc=$rc"; log "CHAIN-END rc=$rc"' EXIT
wait_for() {  # WHAT FILE PATTERN-OK PATTERN-FAIL MINUTES
  local i
  for ((i = 0; i < $5; i++)); do
    grep -q "$3" "$2" 2>/dev/null && return 0
    grep -q "$4" "$2" 2>/dev/null && { log "$1 failed"; exit 6; }
    sleep 60
  done
  log "$1: waited $5 min"; exit 7
}
log "chain at $(git -C "$H" rev-parse HEAD)"
wait_for build "$W/logs/build38.log" "BUILD-RC=0" "BUILD-RC=[1-9]" 600
wait_for setup "$W/logs/setup.log" "SETUP-DONE" "SETUP-RC=[1-9]" 600
log "3.8 SIF $(sha256sum "$SIF38" | cut -c1-64)"
if [ ! -f "$W/ok/smoke" ]; then
  $LOCK run --slots 4 --mem 16 -- $NICE bash "$H/smoke38.sh" > "$W/logs/smoke38.log" 2>&1
  grep -c "rc=0" "$W/logs/smoke38.log" | grep -qx 4 || { log "SMOKE-FAILED"; exit 8; }
  touch "$W/ok/smoke"
fi
log "smoke ok; waiting for cpu-430"
for ((i = 0; i < 1440; i++)); do  # at most 24 h
  if grep -q "CHAIN-DONE\|CHAIN-STOPPED" "$CPU430" && ! pgrep -f "[c]pu430.py run" > /dev/null; then break; fi
  sleep 60
done
grep -q "CHAIN-DONE\|CHAIN-STOPPED" "$CPU430" || { log "cpu-430: waited 24 h"; exit 7; }
log "cpu-430: $(grep -o "CHAIN-DONE\|CHAIN-STOPPED.*" "$CPU430" | tail -1)"
log "quota $(quota -w | awk '/^\//{print int($2/1048576) " G"}')"
$LOCK run -- $NICE bash "$H/inner.sh"; rc=$?
log "exclusive hold ended rc=$rc"
done_marker "exclusive hold ended rc=$rc"
$LOCK run --slots 16 --mem 64 -- $NICE bash "$H/score.sh"; rc=$?
log "score rc=$rc"
exit $rc
