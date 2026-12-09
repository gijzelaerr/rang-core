#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #445: main vs branch, dev-smoke calibrate, 3 interleaved runs each, load recorded.
cd ~/Build/tmp/20261209-cal-layout
for a in thin br1 br1 thin thin br1; do
  n=$((${n:-0}+1)); echo "$(date -Is) load $(cut -d" " -f1-3 /proc/loadavg) before $a r$n" >> ~/rang-data/outputs/20261209-cal-layout/retime-load.txt
  ./prof.sh run $a r$n
done
