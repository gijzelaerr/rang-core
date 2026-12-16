#!/usr/bin/env bash
# #383 host runs on nash: release wheel of origin/clean-stability-383 (3aa92642) into the run root venv
set -euo pipefail
W=/home/gijs/Worktrees/rang/clean-stability-383
R=/home/gijs/rang-data/outputs/20261216-stability-383
export CARGO_BUILD_JOBS=8 UV_INDEX_URL=https://pypi.org/simple
cd "$W"
python3 tools/wheel/build.py "$R/wheel"
uv venv -q -p 3.12 "$R/venv"
uv pip install -q -p "$R/venv/bin/python" "$R"/wheel/dist/*.whl python-casacore numpy astropy
"$R/venv/bin/python" -c "import rang, rang._core, astropy, rang.stability; print(rang.__version__, rang.__file__)"
"$R/venv/bin/rang-core" stability --help 2>&1 | head -3 || true
echo BUILD-DONE
