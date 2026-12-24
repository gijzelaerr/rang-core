# SPDX-License-Identifier: MIT
# Sourced by the wsc38 scripts on nash (research/g7-nash.md section 10): g7-nash's env.sh with
# this amendment's run root. setup.sh here is ../setup.sh unchanged (it sources this file).
. "$(dirname "${BASH_SOURCE[0]}")/../env.sh"
W=/home/gijs/rang-data/outputs/20261223-wsc38
R=$W/g7                                         # step 1 and 2 (G7's case)
V=$R/venv-070
Q=$W/q                                          # step 3 (#430 R0s, Q-conv)
SIF38=/home/gijs/rang-data/oracles/wsclean-native-nash-3.8/rang-wsclean-native-nash_3.8.sif
FT=/home/gijs/rang-data/outputs/20261221-fair-430   # amendment 14's run root (inputs, R's scores)
PY=/home/gijs/rang-data/outputs/20261214-caracal-compare-S0/venv/bin/python
CPU430=/home/gijs/rang-data/outputs/20261223-cpu-430/chain.log
