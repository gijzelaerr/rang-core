#!/bin/bash
# SPDX-License-Identifier: MIT
# P10 at D size with -memory-limit 8: the four arms of section 8, each in its own exclusive heavy_lock hold with the GPU
# lock inside it; stops at the first failure (research/p10-fourier-minor.md, section 8).
set -euo pipefail
export DSIZE_SETTINGS=dsize_limit8_settings.txt
W=C:/Users/gijsm/Worktrees/rang/p10-dsize
O=D:/rang/tmp/20261202-p10-dsize
M=C:/Users/gijsm/Github/rang
GB="C:/Program Files/Git/bin/bash.exe"
for arm in off1 on1 off2 on2; do
  printf '%s\n' "# p10-dsize" "Updated $(date '+%Y-%m-%d %H:%M %Z')" \
    "- RUNNING limit-8 arms off1 on1 off2 on2; now $arm, queued at $(date '+%H:%M:%S') (starts: $O/steps.log)." \
    "- Guard: 34 GiB must be available at each arm start." > "$M/outputs/status/p10-dsize.md"
  python "$M/tools/heavy_lock.py" run -- python C:/Users/gijsm/.gpu/gpu_run.py run --owner rang --vram 12 \
    --hours 1.5 --wait-max 0.25 -- "$GB" "$W/research/results/p10-fourier-minor/dsize_arm.sh" \
    "l8-$arm" "${arm%[12]}" "$O/cut300.ms" 28
  echo "ARM $arm done"
done
