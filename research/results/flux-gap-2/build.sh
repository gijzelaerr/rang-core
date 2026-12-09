#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# flux-gap-2: build a venv on nash from this branch's worktree, offline from
# uv's cache (no downloads). Run inside a heavy_lock hold. Usage: build.sh WORKTREE VENV
set -euo pipefail
wt=$1; venv=$2
uv venv --python 3.12 "$venv"
uv pip install --offline --python "$venv/bin/python" "$wt" python-casacore scipy astropy
"$venv/bin/python" -c "import rang, rang.core; print(rang.core.extension().__file__)"
git -C "$wt" rev-parse HEAD > "$venv/BUILD_COMMIT"
