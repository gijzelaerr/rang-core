#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #456: the calibrate stage alone on dev-cal, timed (/usr/bin/time -v;
# sample.py: CPU and RSS of the parent and the child apart), on a fresh
# writable copy of the fixture's MS, with the configuration dev_bench wrote.
# Cut timings. The copy is left for removal by exact path.
# time.sh ARM TAG CONFIG  (ARM: main, or half / cost: the branch's build
# with RANG_CAL_CONCURRENT_SPLIT=ARM)
set -uo pipefail
R=$HOME/rang-data/outputs/20261210-cal-concurrent-budget
arm=$1; tag=$2; cfg=$3; d=$R/time/dev-cal-$arm-$tag
[ -e "$d" ] && { echo "$d exists"; exit 1; }
venv=branch; [ "$arm" = main ] && venv=main
env_split=(); [ "$arm" != main ] && env_split=(RANG_CAL_CONCURRENT_SPLIT="$arm")
mkdir -p "$d"
cp -r "$HOME/rang-data/dev-fixtures/dev-cal/dev-cal.ms" "$d/dev-cal.ms"
chmod -R u+w "$d/dev-cal.ms"
load=$(cut -d' ' -f1-3 /proc/loadavg)
s=$(date +%s.%N)
env "${env_split[@]}" RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8 /usr/bin/time -v -o "$d/time.txt" \
  "$R/venv-$venv/bin/rang-core" calibrate "$cfg" "$d/dev-cal.ms" --run-dir "$d/run" > "$d/calibrate.log" 2>&1 &
pid=$!
python3 "$R/sample.py" "$pid" "$d/samples.tsv" &
sp=$!
wait $pid; rc=$?
e=$(date +%s.%N)
wait $sp
wall=$(python3 -c "print(round($e - $s, 1))")
u=$(grep "User time" "$d/time.txt" | awk '{print $NF}')
sy=$(grep "System time" "$d/time.txt" | awk '{print $NF}')
rss=$(grep "Maximum resident" "$d/time.txt" | awk '{print $NF}')
peaks=$(python3 "$R/summarise.py" "$d/samples.tsv")
[ -f "$R/times.tsv" ] || printf 'arm\ttag\twall_s\tuser_s\tsys_s\tmaxrss_kb\tparent_cores\tchild_cores\tsum_cores\tparent_rss_gb\tchild_rss_gb\tsum_rss_gb\ttree_rss_gb\trc\tload_before\tdate\n' > "$R/times.tsv"
printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$arm" "$tag" "$wall" "$u" "$sy" "$rss" "$peaks" "$rc" "$load" "$(date -Is)" >> "$R/times.tsv"
(cd "$d/run/calibrate" && find . -type f ! -name '*.json' ! -name '*.log' ! -name table.lock -exec sha256sum {} + | sort -k2 > "$d/tables.sha")
"$R/venv-main/bin/python" -c "
import hashlib, sys, numpy as np
from rang import core_ms
with core_ms.open_table(sys.argv[1]) as t:
    for c in ('FLAG', 'CORRECTED_DATA'):
        print(c, hashlib.sha256(np.ascontiguousarray(t.getcol(c)).tobytes()).hexdigest())
" "$d/dev-cal.ms" > "$d/ms.sha" 2>&1
echo "$(date -Is) $arm $tag wall $wall rc $rc"
