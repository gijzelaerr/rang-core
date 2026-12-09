#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# V5 on nash (research/v5-obit.md section 11, post hoc 2026-12-06): GeMClean, the timed
# binary, as a local source build (.cargo/config.toml: x86-64-v3), and the rang wheel in a
# venv for the S1 simulation and the measures, both at the v5-obit worktree's commit.
# Run under the heavy lock: heavy_lock.py run --slots 8 --mem 8 -- nice -n 19 ionice -c3 build_rang.sh
set -euo pipefail
W=$HOME/Worktrees/rang/v5-obit
B=$HOME/Build/tmp/20261206-v5-obit
R=$HOME/rang-data/outputs/20261206-v5-obit/build
mkdir -p "$B" "$R/bin"
export CARGO_BUILD_JOBS=8
cd "$W"
c=$(git rev-parse --short=8 HEAD)
git rev-parse HEAD > "$R/rang-commit.txt"
CARGO_TARGET_DIR=$B/target /usr/bin/time -v -o "$R/gemclean-build.time" \
  cargo build --release --locked --manifest-path core/Cargo.toml --bin gemclean > "$R/gemclean-build.log" 2>&1
cp "$B/target/release/gemclean" "$R/bin/gemclean-$c"
sha256sum "$R/bin/gemclean-$c" > "$R/gemclean-sha256.txt"
rm -rf "$B/target" "$B/wheel"
/usr/bin/time -v -o "$R/wheel-build.time" python3 tools/wheel/build.py "$B/wheel" > "$R/wheel-build.log" 2>&1
rm -rf "$W/.venv"
uv venv -q -p /usr/bin/python3 "$W/.venv"
uv pip install -q -p "$W/.venv/bin/python" --index-url https://pypi.org/simple "$B"/wheel/dist/*.whl \
  astropy scipy python-casacore
"$W/.venv/bin/python" -c "import rang; print(rang.__version__)" > "$R/venv.txt"
uv pip freeze -p "$W/.venv/bin/python" >> "$R/venv.txt"
"$R/bin/gemclean-$c" --help > "$R/gemclean-help.txt" 2>&1 || true
echo BUILD-DONE
