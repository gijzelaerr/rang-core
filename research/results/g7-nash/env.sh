# SPDX-License-Identifier: MIT
# Sourced by the g7-nash scripts on nash (research/g7-nash.md).
R=/home/gijs/rang-data/outputs/20261222-g7-nash
V=$R/venv-070                                   # snelkat==0.7.0 from PyPI
WHEEL_SHA=7b007ed75ff296a9bac9068a238e542e9dcc0454eacdc2006ddfc09817f19bc0
SIFD=/home/gijs/rang-data/oracles/wsclean-native-nash
SIF=$SIFD/rang-wsclean-native-nash_3.7.sif
export RANG_HEAVY_LOCK=$HOME/rang-data/locks/heavy RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 RANG_HEAVY_NICE=19
LOCK="python3 /home/gijs/Github/rang/tools/heavy_lock.py"
NICE="nice -n 19 ionice -c3"
# cal.ms is rebuilt with the recipe's code (4eea9dff, research/results/cal2-rebuild/README.md)
CR=/home/gijs/rang-data/outputs/20261215-cal2-rebuild
HPY="$CR/src/.venv/bin/python -I"
HELD="$CR/src/examples/gemclean_heldout_real.py"
EX=/home/gijs/Github/rang/examples                # gemclean_bench_compare.py (weights), main checkout
