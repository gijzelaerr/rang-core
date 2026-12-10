# SPDX-License-Identifier: MIT
# build.sh <arm> <checkout>: the arm's venv with the extension of <checkout> (nash).
# After research/results/flag-overlap's recipe (issue #174).
set -e
ARM=$1; SRC=$2
B=~/Build/tmp/20261209-reader-nozero
cd "$SRC"
uv venv -q -p 3.12 $B/$ARM-venv
uv pip install -q -p $B/$ARM-venv/bin/python --index-url https://pypi.org/simple maturin==1.16.0 pyyaml numpy
export RUSTUP_TOOLCHAIN=1.93 CARGO_TARGET_DIR=$PWD/target VIRTUAL_ENV=$B/$ARM-venv
$B/$ARM-venv/bin/maturin develop --release --uv -q
cat > $B/$ARM-venv/bin/rang-core-timed <<SH
#!/bin/sh
exec $B/$ARM-venv/bin/python $B/phase_timer.py "\$@"
SH
chmod +x $B/$ARM-venv/bin/rang-core-timed
$B/$ARM-venv/bin/python -c "import rang; print('$ARM', rang.__version__)"
echo BUILD_DONE $ARM
