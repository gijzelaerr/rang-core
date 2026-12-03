#!/bin/bash
# SPDX-License-Identifier: MIT
# one selfcal round (Sp) on the dev-img-3k cut, off and on
set -u
S=D:/rang/tmp/20261202-selfcal-sensitivity
W=C:/Users/gijsm/Worktrees/rang/p10-default
cd $W
common="--fixtures $S/fx3k --d-cfg $S/Dcfg --rang-core $W/.venv/Scripts/rang-core.exe --threads 16 --stages selfcal --set image.channels_out=4 --set selfcal.rounds=1 --set selfcal.input_column=DATA"
T='selfcal.terms=[{type: Sp, solint: 120}]'
echo "start $(date -Is)"
.venv/Scripts/python tools/dev_bench.py dev-img-3k $common --set "$T" --out $S/sc3k-off --set 'image.extra_args=["-nmiter","2"]' ; echo "off $? $(date -Is)"
.venv/Scripts/python tools/dev_bench.py dev-img-3k $common --set "$T" --out $S/sc3k-on --set 'image.extra_args=["-nmiter","2","-multiscale-fourier-resync"]'; echo "on $? $(date -Is)"
echo "end $(date -Is)"
