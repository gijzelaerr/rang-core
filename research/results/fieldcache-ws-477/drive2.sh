#!/bin/bash
# SPDX-License-Identifier: MIT
# fieldcache-ws-477: after the two main-1 benches (drive1): the branch's
# benches, then 3+3 timing runs per configuration, interleaved.
cd "$HOME/rang-data/outputs/20261212-fieldcache-ws-477" || exit 1
while pgrep -f '[n]ash.sh bench' > /dev/null; do sleep 20; done
./nash.sh bench as_is branch-1
./nash.sh bench uniform branch-1
for cfg in as_is uniform; do
  ./nash.sh time $cfg main 1
  ./nash.sh time $cfg branch 1
  ./nash.sh time $cfg branch 2
  ./nash.sh time $cfg main 2
  ./nash.sh time $cfg main 3
  ./nash.sh time $cfg branch 3
done
echo "DRIVE2 DONE $(date -Is)"
