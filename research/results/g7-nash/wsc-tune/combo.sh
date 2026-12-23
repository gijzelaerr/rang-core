#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Amendment 1, T7 (section 9.2): per arm, the singles that beat T0, combined; run only for an arm
# with two or more. FLAGS come from $R/T7-<ARM>.flags (written from the screen, one line).
set -u
. "$(dirname "$0")/env.sh"
H=$(cd "$(dirname "$0")" && pwd)
log() { echo "$(date --iso-8601=seconds) $*"; }
export PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
for a in WM WN; do
  f="$R/T7-$a.flags"; [ -f "$f" ] || { log "T7 $a not run (fewer than two singles beat T0)"; continue; }
  [ -f "$R/ok/T7-$a-r1" ] && continue
  log "queue T7 $a $(cat "$f")"
  # shellcheck disable=SC2046
  $LOCK run -- $NICE python3 -I "$H/tune.py" run T7 "$a" 1 $(cat "$f"); rc=$?
  log "end T7 $a rc=$rc"; [ $rc = 0 ] && { mkdir -p "$R/ok"; touch "$R/ok/T7-$a-r1"; }
done
log COMBO-DONE
date --iso-8601=seconds > "$R/COMBO-DONE"
