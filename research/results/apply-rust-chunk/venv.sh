#!/bin/bash
# venv.sh <worktree>: the worktree venv with the extension built in release mode
set -eu
W=$1
export RUSTUP_TOOLCHAIN=1.93.1 UV_INDEX_URL=https://pypi.org/simple CARGO_BUILD_JOBS=8
cd $W
[ -x .venv/bin/python ] || uv venv -q -p 3.12 .venv
s=$(date +%s)
uv pip install -q --python .venv/bin/python -e ".[test,beam]" maturin py-spy pyyaml
echo "venv $W $(( $(date +%s) - s )) s rc $?"
