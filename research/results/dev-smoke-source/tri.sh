#!/bin/bash
# SPDX-License-Identifier: MIT
# Tricolour 0.2.1 in WSL on the window of flagwin.py
set -e
export PATH=$HOME/.local/bin:$PATH
T=~/Build/tmp/20261203-dev-smoke-source; mkdir -p $T
[ -d $T/venv ] || uv venv -q --python 3.12 $T/venv
uv pip install -q --python $T/venv/bin/python --default-index https://pypi.org/simple numba numpy donfig
uv pip install -q --python $T/venv/bin/python --default-index https://pypi.org/simple --no-deps tricolour==0.2.1
uv pip freeze --python $T/venv/bin/python
$T/venv/bin/python /mnt/c/Users/gijsm/Worktrees/rang/dev-smoke-source/research/results/dev-smoke-source/tricolour_win.py /mnt/d/rang/tmp/20261203-dev-smoke-source/win.npz
