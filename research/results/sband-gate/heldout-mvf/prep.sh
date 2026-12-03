#!/bin/bash
set -eu
V=/d/rang/tmp/20261203-sband-fetch-venv
export UV_INDEX_URL=https://pypi.org/simple
R=/c/Users/gijsm/Worktrees/rang/sband-heldout-fetch/research/results/sband-gate/scripts/sg_refetch.py
[ -e $V/Scripts/python.exe ] || uv venv -q --python 3.11 $V
uv pip install -q --python $V/Scripts/python.exe katdal==0.23 katsdptelstate==1.0.0 "setuptools<81" requests==2.34.2 numpy==2.4.6 dask==2026.11.0
cd /d/rang/data/sband-heldout-mvf
$V/Scripts/python.exe $R list . 1747682474 17 35
$V/Scripts/python.exe $R list . 1680455600 43
