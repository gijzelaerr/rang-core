#!/usr/bin/env bash
# #537/#538 on nash: release wheel of origin/main 219feaa5 into the run root's venv
# (as eso-count-399's build.sh).
set -euo pipefail
W=/home/gijs/Worktrees/rang/host-537-538
R=/home/gijs/rang-data/outputs/20261216-host-537-538
export CARGO_BUILD_JOBS=8 UV_INDEX_URL=https://pypi.org/simple
cd "$W"
git log --oneline -1
python3 tools/wheel/build.py "$R/wheel"
uv venv -q -p 3.12 "$R/venv"
uv pip install -q -p "$R/venv/bin/python" "$R"/wheel/dist/*.whl python-casacore numpy
cd /tmp && "$R/venv/bin/python" - <<'PY'
import inspect, rang, rang.split, rang.cal_chunks
print(rang.__version__, rang.__file__)
assert "rows_identity" in inspect.getsource(rang.split), "split is pre-#538"
assert "accumulate_seen" in inspect.getsource(rang.cal_chunks), "cal_chunks is pre-#537"
print("head has #537 and #538")
PY
echo BUILD-DONE
