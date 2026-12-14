#!/bin/bash
# SPDX-License-Identifier: MIT
# parang-483: the kernel alone (main, branch, main, branch), 3 + 3 calibrate
# timing runs interleaved (main, branch, branch, main, main, branch), then
# the dev_bench identity runs (main twice, the branch once). Each timing
# run's MS copy is removed by its exact path once its hashes are written.
cd /home/gijs/rang-data/outputs/20261214-parang-483 || exit 1
./nash.sh micro main
./nash.sh micro branch
./nash.sh micro main
./nash.sh micro branch
./nash.sh time main 1
rm -rf "/home/gijs/rang-data/outputs/20261214-parang-483/time/main-1/dev-cal.ms"
./nash.sh time branch 1
rm -rf "/home/gijs/rang-data/outputs/20261214-parang-483/time/branch-1/dev-cal.ms"
./nash.sh time branch 2
rm -rf "/home/gijs/rang-data/outputs/20261214-parang-483/time/branch-2/dev-cal.ms"
./nash.sh time main 2
rm -rf "/home/gijs/rang-data/outputs/20261214-parang-483/time/main-2/dev-cal.ms"
./nash.sh time main 3
rm -rf "/home/gijs/rang-data/outputs/20261214-parang-483/time/main-3/dev-cal.ms"
./nash.sh time branch 3
rm -rf "/home/gijs/rang-data/outputs/20261214-parang-483/time/branch-3/dev-cal.ms"
./nash.sh bench main-1 main-2 branch-1
echo "DRIVE DONE $(date -Is)"
