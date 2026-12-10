#!/usr/bin/env bash
# Issue #448: the whole measurement sequence on nash, each job under the heavy lock.
set -uo pipefail
B=/home/gijs/Build/tmp/20261210-boxfilter-small
L="python3 /home/gijs/Github/rang/tools/heavy_lock.py run --slots 8 --mem 12 -- nice -n 19 ionice -c3 $B/bench.sh"
echo "$(date -Is) phase 1"
$L hist & $L ident main & wait
echo "$(date -Is) phase 2"
$L ident branch main
$L prep
echo "$(date -Is) phase 3 flag"
n=0; for a in main branch branch main main branch; do n=$((n+1)); $L flagtime $a r$n; done
echo "$(date -Is) phase 4 calibrate"
n=0; for a in main branch branch main main branch; do n=$((n+1)); $L caltime $a r$n; done
echo "$(date -Is) all done"
