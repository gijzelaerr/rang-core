#!/bin/bash
# SPDX-License-Identifier: MIT
set -u
S=D:/rang/tmp/20261202-selfcal-sensitivity
W=C:/Users/gijsm/Worktrees/rang/p10-default
cd $W
common="--fixtures $S/fixtures --d-cfg $S/Dcfg --rang-core $W/.venv/Scripts/rang-core.exe --threads 16 --keep"
.venv/Scripts/python tools/dev_bench.py dev-smoke $common --out $S/off > $S/off.out 2>&1; echo "off $? $(date -Is)"
.venv/Scripts/python tools/dev_bench.py dev-smoke $common --out $S/on --set image.extra_args='["-multiscale-fourier-resync"]' > $S/on.out 2>&1; echo "on $? $(date -Is)"
