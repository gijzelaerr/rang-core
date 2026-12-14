#!/bin/bash
# SPDX-License-Identifier: MIT
# asec-521: a profiled run of each arm (prof521 timers; not timing runs),
# then 3 + 3 timing runs interleaved (main, branch, branch, main, main,
# branch), then the dev_bench identity runs (main twice, the branch once).
# Each run's MS copy is removed by its exact path once its hashes are written.
cd /home/gijs/rang-data/outputs/20261214-asec-521 || exit 1
./nash.sh time branch prof prof
rm -rf /home/gijs/rang-data/outputs/20261214-asec-521/time/branch-prof/dev-cal.ms /home/gijs/rang-data/outputs/20261214-asec-521/time/branch-prof/dev-cal.ms.flagversions
./nash.sh time main prof prof
rm -rf /home/gijs/rang-data/outputs/20261214-asec-521/time/main-prof/dev-cal.ms /home/gijs/rang-data/outputs/20261214-asec-521/time/main-prof/dev-cal.ms.flagversions
./nash.sh time main 1
rm -rf /home/gijs/rang-data/outputs/20261214-asec-521/time/main-1/dev-cal.ms /home/gijs/rang-data/outputs/20261214-asec-521/time/main-1/dev-cal.ms.flagversions
./nash.sh time branch 1
rm -rf /home/gijs/rang-data/outputs/20261214-asec-521/time/branch-1/dev-cal.ms /home/gijs/rang-data/outputs/20261214-asec-521/time/branch-1/dev-cal.ms.flagversions
./nash.sh time branch 2
rm -rf /home/gijs/rang-data/outputs/20261214-asec-521/time/branch-2/dev-cal.ms /home/gijs/rang-data/outputs/20261214-asec-521/time/branch-2/dev-cal.ms.flagversions
./nash.sh time main 2
rm -rf /home/gijs/rang-data/outputs/20261214-asec-521/time/main-2/dev-cal.ms /home/gijs/rang-data/outputs/20261214-asec-521/time/main-2/dev-cal.ms.flagversions
./nash.sh time main 3
rm -rf /home/gijs/rang-data/outputs/20261214-asec-521/time/main-3/dev-cal.ms /home/gijs/rang-data/outputs/20261214-asec-521/time/main-3/dev-cal.ms.flagversions
./nash.sh time branch 3
rm -rf /home/gijs/rang-data/outputs/20261214-asec-521/time/branch-3/dev-cal.ms /home/gijs/rang-data/outputs/20261214-asec-521/time/branch-3/dev-cal.ms.flagversions
./nash.sh bench main-1 main-2 branch-1
echo "DRIVE DONE $(date -Is)"
