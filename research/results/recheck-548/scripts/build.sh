#!/bin/bash
# Build the rang wheel from origin/main (worktree recheck-548) and unpack it to rangpkg.
set -u
source "$HOME/.rang-env.sh"
R=$HOME/rang-data/outputs/20261217-recheck-548
W=$HOME/Worktrees/rang/recheck-548
cd "$W"
s=$(date +%s)
python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 8 --mem 16 -- \
  nice -n 19 ionice -c3 env CARGO_BUILD_JOBS=8 "$HOME/Github/rang/.venv/bin/maturin" build --release --compatibility manylinux_2_35 -o "$R/wheel" > "$R/build.log" 2>&1
rc=$?
echo "build rc=$rc $(( $(date +%s) - s )) s" >> "$R/build.log"
[ $rc = 0 ] && uv pip install --no-deps --target "$R/rangpkg" "$R"/wheel/*.whl >> "$R/build.log" 2>&1
echo "done rc=$? $(date -Is)" >> "$R/build.log"
