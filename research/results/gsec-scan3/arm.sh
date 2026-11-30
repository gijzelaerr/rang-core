#!/bin/bash
# arm.sh <name>: flag, calibrate, apply on a fresh dev-smoke copy with arm-<name>.yaml
set -u
export RAYON_NUM_THREADS=6 OMP_NUM_THREADS=6
B=/d/rang/tmp/20261130-gsec-scan3; O=$B/arms/$1; RC=/c/Users/gijsm/Github/rang/.venv/Scripts/rang-core.exe
mkdir -p $O && cp -r /d/rang/tmp/20261130-run-speed/fixtures/dev-smoke/dev-smoke.ms $O/ && chmod -R u+w $O/dev-smoke.ms
for st in flag calibrate apply; do
  s=$SECONDS; $RC $st $B/arm-$1.yaml $O/dev-smoke.ms --run-dir $O/run > $O/$st.log 2>&1; rc=$?
  echo "$st rc $rc $((SECONDS-s)) s" >> $O/times.txt; [ $rc -eq 0 ] || break
done
