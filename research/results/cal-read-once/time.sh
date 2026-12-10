#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #78: the calibrate stage alone, timed (/usr/bin/time -v), on a fresh
# copy of the fixture's MS (dev-cal: the fixture; dev-smoke: the flagged copy
# made by `time.sh prep`), with the configuration dev_bench wrote for the
# count runs. Cut timings; the outputs are hashed (tables.sha).
# time.sh prep | time.sh run FIXTURE ARM MODE(on|off) TAG
set -uo pipefail
R=$HOME/rang-data/outputs/20261210-cal-read-once
case $1 in
prep)  # dev-smoke after its flag stage, kept
  [ -e "$R/prep" ] && { echo "$R/prep exists"; exit 1; }
  "$R/venv-main/bin/python" "$R/src-main/tools/dev_bench.py" dev-smoke \
    --rang-core "$R/venv-main/bin/rang-core" --threads 8 --stages flag --keep --out "$R/prep" \
    > "$R/prep.out" 2>&1; echo "prep rc $?" ;;
run)
  fx=$2; arm=$3; mode=$4; tag=$5; d=$R/time/$fx-$arm-$mode-$tag
  [ -e "$d" ] && { echo "$d exists"; exit 1; }
  mkdir -p "$d"
  if [ "$fx" = dev-cal ]; then src=$HOME/rang-data/dev-fixtures/dev-cal/dev-cal.ms
  else src=$R/prep/dev-smoke.ms; fi
  cfg=$R/bench/count-$fx-main-on/$fx.yaml
  cp -a "$src" "$d/$fx.ms"
  [ -d "$src.flagversions" ] && cp -a "$src.flagversions" "$d/"
  # the dev-cal fixture is read-only (dr-xr-xr-x) and cp -a keeps that; calibrate
  # refuses a read-only MS (the first dev-cal phase 2 ended rc=1 at ~48 s)
  chmod -R u+w "$d/$fx.ms"; [ -d "$d/$fx.ms.flagversions" ] && chmod -R u+w "$d/$fx.ms.flagversions"
  envs=(RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8); [ "$mode" = off ] && envs+=(RANG_FIELD_CACHE=0)
  load=$(cut -d' ' -f1-3 /proc/loadavg)
  s=$(date +%s.%N)
  env "${envs[@]}" /usr/bin/time -v -o "$d/time.txt" \
    "$R/venv-$arm/bin/rang-core" calibrate "$cfg" "$d/$fx.ms" --run-dir "$d/run" > "$d/calibrate.log" 2>&1
  rc=$?; e=$(date +%s.%N)
  wall=$(python3 -c "print(round($e - $s, 1))")
  u=$(grep "User time" "$d/time.txt" | awk '{print $NF}')
  sy=$(grep "System time" "$d/time.txt" | awk '{print $NF}')
  rss=$(grep "Maximum resident" "$d/time.txt" | awk '{print $NF}')
  [ -f "$R/times.tsv" ] || printf 'fixture\tarm\tmode\ttag\twall_s\tuser_s\tsys_s\tmaxrss_kb\trc\tload_before\tdate\n' > "$R/times.tsv"
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$fx" "$arm" "$mode" "$tag" "$wall" "$u" "$sy" "$rss" "$rc" "$load" "$(date -Is)" >> "$R/times.tsv"
  (cd "$d/run/calibrate" 2>/dev/null && find . -type f ! -name '*.json' ! -name '*.log' ! -name table.lock -exec sha256sum {} + | sort -k2 > "$d/tables.sha")
  # FLAG of the copy (calibrate writes it), then the copy is removed
  "$R/venv-main/bin/python" -c "
import hashlib, sys, numpy as np
from rang import core_ms
with core_ms.open_table(sys.argv[1]) as t:
    print(hashlib.sha256(np.ascontiguousarray(t.getcol('FLAG')).tobytes()).hexdigest())
" "$d/$fx.ms" > "$d/flag.sha" 2>&1
  for p in "$d/$fx.ms" "$d/$fx.ms.flagversions"; do
    case "$p" in "$R"/time/*/dev-*.ms|"$R"/time/*/dev-*.ms.flagversions)
      [ -d "$p" ] && ls -d "$p" && rm -r -- "$p" ;; esac
  done
  echo "$(date -Is) $fx $arm $mode $tag wall $wall rc $rc" ;;
*) echo "unknown $1"; exit 2 ;;
esac
