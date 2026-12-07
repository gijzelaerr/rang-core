#!/bin/bash
# F8: disk figures for copies (2026-12-04): a one-off check had read du's output with the path's digits.
# size_g PATH: GiB used under PATH (du's first field only); free_g: GiB free on D: (df's figure only).
size_g(){ du -sk "$1" 2>/dev/null | cut -f1 | awk '{printf "%d", ($1 + 1048575) / 1048576}'; }
free_g(){ df -k --output=avail ${1:-/d} | tail -1 | awk '{printf "%d", $1 / 1048576}'; }
# copy_ok NASH_G HERE_G [FREE_G]: 0 when the copy (NASH_G - HERE_G) leaves at least 150 GiB free
copy_ok(){ local f=${3:-$(free_g)}; [ $((f - ($1 - $2))) -ge 150 ]; }
if [ "${1:-}" = --test ]; then
  d=$(mktemp -d)/run-20261128-f8/x; mkdir -p $d; head -c 3000000 /dev/zero > $d/a
  s=$(size_g $d); [ "$s" = 1 ] && echo "ok   size_g of a path with digits: $s GiB" || { echo "FAIL size_g: $s"; exit 1; }
  copy_ok 236 25 662 && echo "ok   211 to copy, 662 free: allowed" || { echo FAIL; exit 1; }
  copy_ok 236 25 300 && { echo "FAIL 300 free allowed"; exit 1; } || echo "ok   211 to copy, 300 free: refused"
  rm -rf "${d%/run-20261128-f8/x}"
fi
