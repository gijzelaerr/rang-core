#!/bin/bash
# build.sh <arm> (nash): detached checkout of 2256c68b in the run root, the
# probe diff applied for arm `fill`, and its venv with the extension.
set -e
ARM=$1; R=~/rang-data/outputs/20261211-bool-decode-490; C=2256c68b
git -C ~/Github/rang fetch -q origin
[ -d $R/src-$ARM ] || git -C ~/Github/rang worktree add -q --detach $R/src-$ARM $C
cd $R/src-$ARM
[ "$ARM" = fill ] && { git apply --check $R/probe-fill.diff && git apply $R/probe-fill.diff; }
git merge-base --is-ancestor 61c33739 HEAD && echo "has #461"
[ -d $R/$ARM-venv ] || uv venv -q -p 3.12 $R/$ARM-venv
uv pip install -q -p $R/$ARM-venv/bin/python --index-url https://pypi.org/simple maturin==1.16.0 pyyaml numpy
export RUSTUP_TOOLCHAIN=1.93 CARGO_TARGET_DIR=$PWD/target VIRTUAL_ENV=$R/$ARM-venv
$R/$ARM-venv/bin/maturin develop --release --uv -q
$R/$ARM-venv/bin/python -c "import rang; print('$ARM', rang.__version__)"
git -C $R/src-$ARM diff --stat
echo BUILD_DONE $ARM
