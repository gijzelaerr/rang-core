#!/bin/bash
# SPDX-License-Identifier: MIT
# The runs of p10-fourier-minor.md 9.5, each in its own exclusive hold with the GPU lock inside;
# waits while a GPU job runs or is queued; stops at the first failure: timing_run.sh ARM ...
set -u
S=D:/rang/tmp/20261203-p10-timing
W=C:/Users/gijsm/Worktrees/rang/p10-default
L=C:/Users/gijsm/Github/rang/tools/heavy_lock.py
U=C:/Users/gijsm/.gpu/gpu_run.py
for arm in "$@"; do
  while [ -n "$(python $U lock-holder)" ] || python $L status | grep -q "gpu_run"; do sleep 60; done
  echo "$(date -Is) queued $arm"
  python $L run -- python $U run --owner rang --vram 12 --hours 1 --wait-max 0.25 -- \
    $W/.venv/Scripts/python.exe $W/research/results/p10-fourier-minor/timing_arm.py $S $arm || exit 1
  echo "$(date -Is) done $arm"
done
echo "end $(date -Is)"
