#!/bin/bash
# SPDX-License-Identifier: MIT
# apply-terms-516: the kernel bench, then 3 + 3 dev-cal calibrate timing runs
# interleaved (main, branch, branch, main, main, branch), then the dev_bench
# identity runs (main twice, the branch once). Each run's MS copy is removed
# by its exact path once its hashes are written.
cd /home/gijs/rang-data/outputs/20261214-apply-terms-516 || exit 1
./micro.sh > micro.log 2>&1
./nash.sh time main 1
rm -rf "/home/gijs/rang-data/outputs/20261214-apply-terms-516/time/main-1/dev-cal.ms" "/home/gijs/rang-data/outputs/20261214-apply-terms-516/time/main-1/dev-cal.ms.flagversions"
./nash.sh time branch 1
rm -rf "/home/gijs/rang-data/outputs/20261214-apply-terms-516/time/branch-1/dev-cal.ms" "/home/gijs/rang-data/outputs/20261214-apply-terms-516/time/branch-1/dev-cal.ms.flagversions"
./nash.sh time branch 2
rm -rf "/home/gijs/rang-data/outputs/20261214-apply-terms-516/time/branch-2/dev-cal.ms" "/home/gijs/rang-data/outputs/20261214-apply-terms-516/time/branch-2/dev-cal.ms.flagversions"
./nash.sh time main 2
rm -rf "/home/gijs/rang-data/outputs/20261214-apply-terms-516/time/main-2/dev-cal.ms" "/home/gijs/rang-data/outputs/20261214-apply-terms-516/time/main-2/dev-cal.ms.flagversions"
./nash.sh time main 3
rm -rf "/home/gijs/rang-data/outputs/20261214-apply-terms-516/time/main-3/dev-cal.ms" "/home/gijs/rang-data/outputs/20261214-apply-terms-516/time/main-3/dev-cal.ms.flagversions"
./nash.sh time branch 3
rm -rf "/home/gijs/rang-data/outputs/20261214-apply-terms-516/time/branch-3/dev-cal.ms" "/home/gijs/rang-data/outputs/20261214-apply-terms-516/time/branch-3/dev-cal.ms.flagversions"
./nash.sh bench main-1 main-2 branch-1
echo "DRIVE DONE $(date -Is)"
