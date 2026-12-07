#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# #65 smoke (engineering, research/selfcal-caracal-65.md 7 step 4): every arm on
# the 300 s smoke cut. Order: Owg L1 cold (fills the numba cache; its compile time
# is reported), R, Owg L1, Owg L2, Ows (the faster layout decided after; Ows uses
# L1 here). Run inside one shared hold (16 slots). Arguments, each a quoted
# "ARM KIND TAG LAYOUT", replace the list.
set -uo pipefail
H=$(dirname "$(realpath "$0")")
specs=("Owg smoke s-Owg-L1-cold L1" "R smoke s-R" "Owg smoke s-Owg-L1 L1"
       "Owg smoke s-Owg-L2 L2" "Ows smoke s-Ows-L1 L1")
[ $# -gt 0 ] && specs=("$@")
for spec in "${specs[@]}"; do
  set -- $spec
  echo "$(date --iso-8601=seconds) start $3"
  rc=0; "$H/run_one.sh" "$@" || rc=$?
  echo "$(date --iso-8601=seconds) end $3 rc=$rc"
done
