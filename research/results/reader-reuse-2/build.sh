# SPDX-License-Identifier: MIT
# build.sh <arm> <checkout>: the arm's venv with the extension of <checkout> (nash).
# After research/results/reader-reuse/build.sh (#460, #461).
set -e
ARM=$1; SRC=$2
R=~/rang-data/outputs/20261210-reader-reuse-2
cd "$SRC"
[ -d $R/$ARM-venv ] || uv venv -q -p 3.12 $R/$ARM-venv
uv pip install -q -p $R/$ARM-venv/bin/python --index-url https://pypi.org/simple maturin==1.16.0 pyyaml numpy
export RUSTUP_TOOLCHAIN=1.93 CARGO_TARGET_DIR=$PWD/target VIRTUAL_ENV=$R/$ARM-venv
$R/$ARM-venv/bin/maturin develop --release --uv -q
cat > $R/$ARM-venv/bin/rang-core-timed <<SH
#!/bin/sh
exec $R/$ARM-venv/bin/python $R/phase_timer.py "\$@"
SH
chmod +x $R/$ARM-venv/bin/rang-core-timed
$R/$ARM-venv/bin/python -c "import rang; print('$ARM', rang.__version__)"
echo BUILD_DONE $ARM
