#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# sd-parallel (research/sd-parallel.md): build one arm's venv on nash from a
# worktree. Run inside a heavy_lock hold.
# Usage: build.sh WORKTREE VENV
set -euo pipefail
wt=$1; venv=$2
uv venv --python 3.12 "$venv"
uv pip install --python "$venv/bin/python" --index-url https://pypi.org/simple "$wt" python-casacore scipy
"$venv/bin/python" -c "import rang, rang.core; print(rang.core.extension().__file__)"
git -C "$wt" rev-parse HEAD > "$venv/BUILD_COMMIT"
