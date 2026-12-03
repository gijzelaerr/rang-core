#!/bin/bash
# SPDX-License-Identifier: MIT
# The runs of p10-fourier-minor.md 9.5, each in its own exclusive hold with the GPU lock inside;
# before queueing it waits while a GPU job runs or is queued, then for the memory (the guard's
# figure, every 5 minutes, at most 45: exit 3); stops at the first failure: timing_run.sh ARM ...
set -u
S=D:/rang/tmp/20261203-p10-timing
W=C:/Users/gijsm/Worktrees/rang/p10-default
L=C:/Users/gijsm/Github/rang/tools/heavy_lock.py
U=C:/Users/gijsm/.gpu/gpu_run.py
PY=$W/.venv/Scripts/python.exe
for arm in "$@"; do
  case $arm in a-*) need=38 ;; b-*) need=26 ;; c-*) need=19 ;; *) need=23 ;; esac
  tries=0
  while :; do
    while [ -n "$(python $U lock-holder)" ] || python $L status | grep -q "gpu_run"; do sleep 60; done
    have=$($PY -c "import psutil; print(int(psutil.virtual_memory().available / 2**30))")
    echo "$(date -Is) $arm: $have GiB available, $need needed"
    [ "$have" -ge "$need" ] && break
    tries=$((tries + 1)); [ $tries -gt 9 ] && { echo "$(date -Is) memory short for 45 minutes, $arm not started"; exit 3; }
    sleep 300
  done
  echo "$(date -Is) queued $arm"
  python $L run -- python $U run --owner rang --vram 12 --hours 1 --wait-max 0.25 -- \
    $PY $W/research/results/p10-fourier-minor/timing_arm.py $S $arm || exit 1
  echo "$(date -Is) done $arm"
done
echo "end $(date -Is)"
