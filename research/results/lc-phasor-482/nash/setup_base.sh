#!/bin/bash
# Issue #482 (phasor recurrence): run root, the base worktree at origin/main,
# its build, and this task's own copy of the dev-img-3k cut.
# Usage: setup_base.sh   (nohup; takes its own lock holds)
set -uo pipefail
. ~/.rang-env.sh
export UV_LINK_MODE=copy
R=$HOME/rang-data/outputs/20261214-lc-phasor-482
LOCK="python3 $HOME/Github/rang/tools/heavy_lock.py run"
mkdir -p "$R/inputs" "$R/logs" "$R/scripts"
cd "$HOME/Github/rang"
git fetch -q origin
[ -d "$R/wt-base" ] || git worktree add --detach "$R/wt-base" origin/main
git -C "$R/wt-base" rev-parse HEAD > "$R/logs/base.sha"
if [ ! -d "$R/inputs/dev-img-3k.ms" ]; then
  /usr/bin/time -v -o "$R/logs/copy.time" $LOCK --slots 1 --mem 2 -- nice -n 19 ionice -c3 \
    cp -r "$HOME/rang-data/dev-fixtures/dev-img-3k/dev-img-3k.ms" "$R/inputs/dev-img-3k.ms"
fi
/usr/bin/time -v -o "$R/logs/build-base.time" $LOCK --slots 10 --mem 24 -- nice -n 19 ionice -c3 \
  bash "$R/scripts/build_arm.sh" "$R/wt-base" > "$R/logs/build-base.log" 2>&1
echo "setup_base rc=$?" >> "$R/logs/setup.txt"
