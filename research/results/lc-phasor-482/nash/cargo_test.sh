#!/bin/bash
# Issue #482 (phasor recurrence): the light-curve tests of `core/` and clippy
# in the branch worktree (run under heavy_lock.py, nice 19).
set -uo pipefail
. ~/.rang-env.sh
R=$HOME/rang-data/outputs/20261214-lc-phasor-482
cd "$R/wt-branch/core"
cargo fmt --check; echo "fmt rc=$?"
cargo test --release --locked --lib lightcurve -- --nocapture --test-threads 1; echo "test rc=$?"
cargo clippy --release --locked --all-targets -- -D warnings; echo "clippy rc=$?"
cargo +1.93 clippy --release --locked --all-targets -- -D warnings; echo "clippy 1.93 rc=$?"
