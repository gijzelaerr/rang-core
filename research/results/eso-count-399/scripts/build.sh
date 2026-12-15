#!/usr/bin/env bash
# #399 on nash: release wheel of origin/main aef31611 into the run root's venv
# (as research/results/host-183-399's build.sh, on branch host-183-399).
set -euo pipefail
W=/home/gijs/Worktrees/rang/eso-count-399
R=/home/gijs/rang-data/outputs/20261215-eso-count-399
export CARGO_BUILD_JOBS=8 UV_INDEX_URL=https://pypi.org/simple
cd "$W"
python3 tools/wheel/build.py "$R/wheel"
uv venv -q -p 3.12 "$R/venv"
uv pip install -q -p "$R/venv/bin/python" "$R"/wheel/dist/*.whl python-casacore numpy
cd "$W" && "$R/venv/bin/python" -c "import rang, rang._core; print(rang.__version__, rang.__file__); import research.results  " 2>/dev/null || true
cd "$W" && PYTHONPATH="$W" "$R/venv/bin/python" -c "import importlib.util as u; s=u.spec_from_file_location('e2', 'research/results/e2-acceptance-scripts/e2_convert.py'); m=u.module_from_spec(s); s.loader.exec_module(m); print('e2_convert ok')"
echo BUILD-DONE
