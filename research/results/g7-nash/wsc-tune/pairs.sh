#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Amendment 1, section 9.5: side-by-side pairs at -j 16 (exclusive, node 1), after setup.sh has
# rebuilt cal.ms and the venv: GD, WN+T4 alternating, three pairs; then GC, WM+T4, three pairs.
# Ends with PAIRS-DONE or PAIRS-FAILED.
set -u
. "$(dirname "$0")/env.sh"
H=$(cd "$(dirname "$0")" && pwd)
log() { echo "$(date --iso-8601=seconds) $*"; }
trap 'rc=$?; [ $rc = 0 ] && { log PAIRS-DONE; date --iso-8601=seconds > "$R/PAIRS-DONE"; } || log "PAIRS-FAILED rc=$rc"' EXIT
export PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
one() {  # ARM REP [FLAGS]
  local a=$1 rep=$2; shift 2
  [ -f "$R/ok/pair-$a-r$rep" ] && return 0
  log "queue pair $a r$rep $*"
  $LOCK run -- $NICE python3 -I "$H/tune.py" run pair "$a" "$rep" "$@"; rc=$?
  log "end pair $a r$rep rc=$rc"; [ $rc = 0 ] || exit $rc
  mkdir -p "$R/ok"; touch "$R/ok/pair-$a-r$rep"
}
for rep in 1 2 3; do one GD $rep; one WN $rep @shm; done
for rep in 1 2 3; do one GC $rep; one WM $rep @shm; done
