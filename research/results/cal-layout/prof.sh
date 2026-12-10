#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #445: dev-smoke calibrate on a flagged copy, optionally sampled with
# gperftools' libprofiler (perf is closed on nash: perf_event_paranoid 4).
# prof.sh prep | prof.sh run ARM TAG [prof]
set -uo pipefail
B=$HOME/Build/tmp/20261209-cal-layout
R=$HOME/rang-data/outputs/20261209-cal-layout
case $1 in
prep)
  rm -rf "$R/prep"
  "$B/venv-thin/bin/python" "$B/src-main/tools/dev_bench.py" dev-smoke \
    --rang-core "$B/venv-thin/bin/rang-core" --threads 8 --stages flag --keep --out "$R/prep" ;;
run)
  arm=$2; tag=$3; d=$R/prof/$arm-$tag
  rm -rf "$d"; mkdir -p "$d"
  cp -a "$R/prep/dev-smoke.ms" "$d/"
  [ -d "$R/prep/dev-smoke.ms.flagversions" ] && cp -a "$R/prep/dev-smoke.ms.flagversions" "$d/"
  pre=()
  [ "${4:-}" = prof ] && pre=(env LD_PRELOAD=/lib/x86_64-linux-gnu/libprofiler.so.0 CPUPROFILE="$d/cpu.prof" CPUPROFILE_FREQUENCY=200)
  s=$(date +%s.%N)
  RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8 /usr/bin/time -v -o "$d/time.txt" \
    "${pre[@]}" "$B/venv-$arm/bin/rang-core" calibrate "$R/prep/dev-smoke.yaml" "$d/dev-smoke.ms" --run-dir "$d/run" \
    > "$d/calibrate.log" 2>&1
  rc=$?; e=$(date +%s.%N)
  wall=$(python3 -c "print(round($e - $s, 1))")
  u=$(grep "User time" "$d/time.txt" | awk '{print $NF}'); sy=$(grep "System time" "$d/time.txt" | awk '{print $NF}')
  echo -e "$arm\t$tag\t${4:-plain}\t$wall\t$u\t$sy\t$rc" | tee -a "$R/prof-times.tsv"
  (cd "$d/run/calibrate" 2>/dev/null && find . -type f ! -name '*.json' ! -name '*.log' -exec sha256sum {} + | sort -k2 > "$d/tables.sha")
  rm -rf "$d/dev-smoke.ms" "$d/dev-smoke.ms.flagversions" ;;
*) echo "unknown $1"; exit 2 ;;
esac
