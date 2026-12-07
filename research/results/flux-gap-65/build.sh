#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# flux-gap-65 (research/flux-gap-65.md section 3): build arm R's venv on nash from
# this branch's worktree (as research/results/sd-parallel/build.sh), plus the
# scorer's astropy. Run inside a heavy_lock hold. Usage: build.sh WORKTREE VENV
set -euo pipefail
wt=$1; venv=$2
uv venv --python 3.12 "$venv"
uv pip install --python "$venv/bin/python" --index-url https://pypi.org/simple "$wt" python-casacore scipy astropy
"$venv/bin/python" -c "import rang, rang.core; print(rang.core.extension().__file__)"
git -C "$wt" rev-parse HEAD > "$venv/BUILD_COMMIT"
# M5's PyBDSF in its own venv: bdsf 1.14.1 calls np.cross on 2-vectors, an error under numpy 2.5.
uv venv --python 3.12 "$venv/../bdsf-venv"
uv pip install --python "$venv/../bdsf-venv/bin/python" --index-url https://pypi.org/simple --only-binary :all: "numpy>=2,<2.3" bdsf==1.14.1 astropy scipy
