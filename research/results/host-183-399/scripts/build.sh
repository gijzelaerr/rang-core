#!/usr/bin/env bash
set -euo pipefail
W=/home/gijs/Worktrees/rang/host-183-399
R=/home/gijs/rang-data/outputs/20261215-host-183-399
export CARGO_BUILD_JOBS=8 UV_INDEX_URL=https://pypi.org/simple
cd "$W"
python3 tools/wheel/build.py "$R/wheel"
uv venv -q -p 3.12 "$R/venv"
uv pip install -q -p "$R/venv/bin/python" "$R"/wheel/dist/*.whl python-casacore numpy
"$R/venv/bin/python" -c "import rang, rang._core; print(rang.__version__, rang.__file__)"
echo BUILD-DONE
