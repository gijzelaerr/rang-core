#!/bin/bash
# SPDX-License-Identifier: MIT
# build.sh <worktree>: the worktree's .venv with its own extension, and
# rang-core-timed (phase_timer.py) beside it (nash)
set -e
W=$1; R=~/rang-data/outputs/20261210-writer-spans
cd "$W"
uv venv -q -p 3.12 .venv
uv pip install -q -p .venv/bin/python --index-url https://pypi.org/simple maturin==1.16.0 pyyaml numpy pytest
export RUSTUP_TOOLCHAIN=1.93 CARGO_TARGET_DIR=$PWD/target VIRTUAL_ENV=$PWD/.venv
.venv/bin/maturin develop --release --uv -q
cat > .venv/bin/rang-core-timed <<SH
#!/bin/sh
exec $W/.venv/bin/python $R/phase_timer.py "\$@"
SH
chmod +x .venv/bin/rang-core-timed
.venv/bin/python -c "import rang; print('$W', rang.__version__)"
echo BUILD_DONE $W $(git rev-parse --short HEAD)
