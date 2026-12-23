#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# g7-nash timed chain (research/g7-nash.md section 5). One exclusive heavy_lock hold per run.
# Ends chain.log with EXCLUSIVE-DONE (and the time) or CHAIN-FAILED.
#   setsid nohup bash chain.sh >> $R/chain.log 2>&1 < /dev/null &
set -u
. "$(dirname "$0")/env.sh"
H=$(cd "$(dirname "$0")" && pwd)
log() { echo "$(date --iso-8601=seconds) $*"; }
trap 'rc=$?; [ $rc = 0 ] && { log EXCLUSIVE-DONE; date --iso-8601=seconds > "$R/EXCLUSIVE-DONE"; } || log "CHAIN-FAILED rc=$rc"' EXIT
export PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
one() {  # ARM J REP
  local n="$1-j$2-r$3"
  [ -f "$R/ok/$n" ] && return 0
  log "queue $n"
  $LOCK run -- $NICE python3 -I "$H/g7_nash.py" run "$1" "$2" "$3"; rc=$?
  log "end $n rc=$rc"; [ $rc = 0 ] || exit $rc
  mkdir -p "$R/ok"; touch "$R/ok/$n"
}
A="GD GC WN WM"; B="WM WN GC GD"
for a in $A; do one "$a" 16 1; done
for a in $B; do one "$a" 16 2; done
for a in $A; do one "$a" 16 3; done
for a in $A; do one "$a" 1 1; done
# Budget contingency (section 5): if the four -j 1 round-1 runs took more than 5,400 s together,
# rounds 2 and 3 at -j 1 run GC and WM only (0.7.0's default pair).
s=$(python3 -c "import json,glob;print(int(sum(json.load(open(f))['wall_s'] for f in glob.glob('$R/runs/*-j1-r1/result.json'))))")
log "j1 round 1 wall sum $s s"
if [ "$s" -gt 5400 ]; then A2="GC WM"; B2="WM GC"; log "contingency: j1 rounds 2-3 GC and WM only"; else A2=$A; B2=$B; fi
for a in $B2; do one "$a" 1 2; done
for a in $A2; do one "$a" 1 3; done
