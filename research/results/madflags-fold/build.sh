#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# madflags-fold: one arm's venv on nash from a worktree (flux-gap-65's
# build.sh without PyBDSF). Run inside a heavy_lock hold. Usage: build.sh SRC VENV
set -euo pipefail
src=$1; venv=$2
uv venv --python 3.12 "$venv"
uv pip install --python "$venv/bin/python" --index-url https://pypi.org/simple "$src" python-casacore scipy astropy
"$venv/bin/python" -c "import rang, rang.core; print(rang.core.extension().__file__)"
git -C "$src" rev-parse HEAD > "$venv/BUILD_COMMIT"
