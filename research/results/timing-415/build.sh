#!/usr/bin/env bash
# #415 on nash: release wheel of origin/main (4dcc8961) into the run root venv
set -euo pipefail
W=/home/gijs/Worktrees/rang/timing-415
R=/home/gijs/rang-data/outputs/20261216-timing-415
export CARGO_BUILD_JOBS=8 UV_INDEX_URL=https://pypi.org/simple
cd "$W"
git log --oneline -1
python3 tools/wheel/build.py "$R/wheel"
uv venv -q -p 3.12 "$R/venv"
uv pip install -q -p "$R/venv/bin/python" "$R"/wheel/dist/*.whl python-casacore numpy astropy
"$R/venv/bin/python" -c "import rang, rang._core; print(rang.__version__, rang.__file__)"
echo BUILD-DONE
