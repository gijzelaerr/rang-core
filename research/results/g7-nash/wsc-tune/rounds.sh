#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Amendment 1 rounds (section 9.3): three fresh -j 16 rounds of each arm with its winner, orders
# WM WN / WN WM / WM WN. FLAGS from $R/win-<ARM>.flags (one line; empty means T0, then the arm
# is not rerun, section 9.4). Ends with ROUNDS-DONE or ROUNDS-FAILED.
set -u
. "$(dirname "$0")/env.sh"
H=$(cd "$(dirname "$0")" && pwd)
log() { echo "$(date --iso-8601=seconds) $*"; }
trap 'rc=$?; [ $rc = 0 ] && { log ROUNDS-DONE; date --iso-8601=seconds > "$R/ROUNDS-DONE"; } || log "ROUNDS-FAILED rc=$rc"' EXIT
export PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
one() {  # ARM REP
  local f="$R/win-$1.flags"
  [ -s "$f" ] || { log "$1: winner is T0, no rounds"; return 0; }
  [ -f "$R/ok/win-$1-r$2" ] && return 0
  log "queue win $1 r$2 $(cat "$f")"
  # shellcheck disable=SC2046
  $LOCK run -- $NICE python3 -I "$H/tune.py" run win "$1" "$2" $(cat "$f"); rc=$?
  log "end win $1 r$2 rc=$rc"; [ $rc = 0 ] || exit $rc
  mkdir -p "$R/ok"; touch "$R/ok/win-$1-r$2"
}
one WM 1; one WN 1; one WN 2; one WM 2; one WM 3; one WN 3
