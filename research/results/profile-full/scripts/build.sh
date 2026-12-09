# SPDX-License-Identifier: MIT
set -e
cd ~/Worktrees/rang/profile-full
B=~/Build/tmp/20261209-profile-full
uv venv -q -p 3.12 $B/venv
uv pip install -q -p $B/venv/bin/python --index-url https://pypi.org/simple maturin==1.16.0 pyyaml numpy py-spy
export RUSTUP_TOOLCHAIN=1.93 CARGO_TARGET_DIR=$PWD/target VIRTUAL_ENV=$B/venv
# debug info in release, codegen unchanged (no RUSTFLAGS override)
export CARGO_PROFILE_RELEASE_DEBUG=line-tables-only CARGO_PROFILE_RELEASE_STRIP=false
$B/venv/bin/maturin develop --release --uv -q
$B/venv/bin/rang-core --version || true
$B/venv/bin/py-spy --version
echo BUILD_DONE
