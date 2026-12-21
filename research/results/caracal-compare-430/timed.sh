#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# caracal-compare-430: one arm of one row under #65's measure.py (wall, peak RSS, CPU),
# nice 19, ionice -c3 (research/caracal-compare-430.md 4). Run inside a heavy_lock hold:
# tier 1 is an exclusive hold with PIN set (cores, e.g. 20-35); tier 2 a shared hold
# (--slots 16), reported as indicative.
# Usage: [PIN=20-35] [TAG=-1gc] timed.sh ROW ARM RUN_ROOT      ARM K|Q|R
# TAG (amendment 13.2, R3's two R phases) suffixes provenance.txt and measure.json.
set -euo pipefail
H=$(dirname "$(realpath "$0")")
r=$1; arm=$2; root=$3
mkdir -p "$root/$arm"
case $arm in K|Q|R) cmd=("$H/$(echo "$arm" | tr 'KQR' 'kqr').sh" "$r" "$root") ;; *) echo "arm $arm"; exit 2 ;; esac
{
  echo "row=$r arm=$arm pin=${PIN:-none} cmd=${cmd[*]}"
  date --iso-8601=seconds
  echo "harness $(git -C "$H" rev-parse HEAD)"
  cat "${RANG_VENV:-/nonexistent}/BUILD_COMMIT" 2>/dev/null || true
  uptime
} > "$root/$arm/provenance${TAG:-}.txt"
pin=(); [ -n "${PIN:-}" ] && pin=(taskset -c "$PIN")
rc=0
"${pin[@]}" nice -n 19 ionice -c3 python3 "$H/../selfcal-caracal-65/measure.py" "$root/$arm/measure${TAG:-}.json" -- "${cmd[@]}" || rc=$?
echo "rc=$rc" >> "$root/$arm/provenance${TAG:-}.txt"
exit $rc
