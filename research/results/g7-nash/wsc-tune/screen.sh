#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Amendment 1 screen (research/g7-nash.md section 9.2): GD and GC once (drift check and the
# scorer's models), then each candidate once on WM and WN at -j 16. One exclusive hold per run.
# A candidate that fails is logged and the screen goes on. Ends with SCREEN-DONE.
#   setsid nohup bash screen.sh >> $R/screen.log 2>&1 < /dev/null &
set -u
. "$(dirname "$0")/env.sh"
H=$(cd "$(dirname "$0")" && pwd)
log() { echo "$(date --iso-8601=seconds) $*"; }
export PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
one() {  # LABEL ARM [FLAGS...]
  local l=$1 a=$2; shift 2
  [ -f "$R/ok/$l-$a-r1" ] && return 0
  log "queue $l $a $*"
  $LOCK run -- $NICE python3 -I "$H/tune.py" run "$l" "$a" 1 "$@"; rc=$?
  log "end $l $a rc=$rc"
  if [ $rc = 0 ]; then mkdir -p "$R/ok"; touch "$R/ok/$l-$a-r1"; fi
}
one gem GD
one gem GC
for a in WM WN; do one T0 $a; done
for a in WN WM; do one T1 $a -parallel-reordering 16; done
for a in WM WN; do one T2 $a -parallel-gridding 4; done
for a in WN WM; do one T3 $a -no-reorder; done
for a in WM WN; do one T4 $a @shm; done
for a in WN WM; do one T5 $a -parallel-deconvolution 2048; done
for a in WM WN; do one T6 $a -parallel-deconvolution 1024; done
log SCREEN-DONE
date --iso-8601=seconds > "$R/SCREEN-DONE"
