#!/bin/bash
# Issue #482 (phasor recurrence): build one arm's extension in its own worktree venv on nash.
# Usage: build_arm.sh <worktree>   (run under heavy_lock.py, nice 19)
set -euo pipefail
. ~/.rang-env.sh
export UV_LINK_MODE=copy
cd "$1"
[ -d .venv ] || uv venv --python 3.14 .venv
uv pip install -q --python .venv/bin/python -r pyproject.toml "maturin==1.16.0"
VIRTUAL_ENV="$PWD/.venv" .venv/bin/python -m maturin develop --release --locked --uv -q
.venv/bin/python -c "import rang, hashlib, pathlib; from rang import core; e = core.extension(); p = pathlib.Path(e.__file__); print(rang.__version__, p, hashlib.sha256(p.read_bytes()).hexdigest(), hasattr(e, 'lightcurve_dft_with_groups'))"
