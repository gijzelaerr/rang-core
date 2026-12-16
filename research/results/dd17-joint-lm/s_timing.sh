#!/usr/bin/env bash
# Wait for the glacier timing window (21:00), then take one exclusive hold for S.
R=D:/rang/outputs/20261215-dd17-420
until [ "$(date +%H)" -ge 21 ]; do sleep 60; done
echo "S-timing start $(date -Iseconds) exclusive" >> $R/times.log
s=$(date +%s)
MSYS_NO_PATHCONV=1 python C:/Users/gijsm/Github/rang/tools/heavy_lock.py run -- bash $R/scripts/s_inner.sh > $R/logs/S-timing.log 2>&1
echo "S-timing end $(date -Iseconds) rc=$? wall=$(( $(date +%s)-s ))s" >> $R/times.log
