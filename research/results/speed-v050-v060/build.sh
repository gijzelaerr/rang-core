#!/usr/bin/env bash
# build.sh <main|v050>: wheel with the checkout's tools/wheel/build.py, venv in the worktree
set -euo pipefail
w=$1
W=$HOME/Worktrees/rang/bench-v050-$w
B=$HOME/Build/tmp/20261206-bench-v050
export CARGO_BUILD_JOBS=8
cd $W
/usr/bin/time -v -o $B/build-$w.time python3 tools/wheel/build.py $B/wheel-$w
uv venv -q -p /usr/bin/python3 $W/.venv
uv pip install -q -p $W/.venv/bin/python --index-url https://pypi.org/simple $B/wheel-$w/dist/*.whl pyyaml
$W/.venv/bin/python -c "import rang; print(rang.__version__)"
$W/.venv/bin/rang-core --help | head -3
echo BUILD-DONE $w
