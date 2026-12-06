#!/bin/bash
# SPDX-License-Identifier: MIT
# selfcal-strategy: build the wheel at the nash worktree's HEAD (f630776f), then
# update the tree, make venv-run from the wheel and mark it ready for arm.sh.
set -euo pipefail
B=$HOME/Build/tmp/20261130-selfcal-strategy
T=$HOME/Worktrees/rang/selfcal-strategy
cd "$T"
test "$(git rev-parse --short=8 HEAD)" = f630776f
rm -rf "$B/wheel"
/usr/bin/time -v -o "$B/wheel.time" python3 tools/wheel/build.py "$B/wheel"
git fetch -q origin selfcal-strategy && git merge -q --ff-only origin/selfcal-strategy
cd "$B"
rm -rf venv-run
uv venv -q -p 3.12 venv-run
UV_INDEX_URL=https://pypi.org/simple uv pip install -q -p venv-run/bin/python wheel/dist/*.whl scipy astropy
venv-run/bin/gemclean -h | grep -q start-model
"$B/smoke.sh" > "$B/smoke.out" 2>&1
touch venv-run.ready
# Queue the five arms only now, so none holds memory while the build runs.
R=$HOME/rang-data/outputs/20261130-selfcal-strategy
for a in A0 A3 A4 A6 Ac; do
  (env -u RANG_HEAVY_LOCK_HELD -u RAYON_NUM_THREADS -u OMP_NUM_THREADS -u MKL_NUM_THREADS -u OPENBLAS_NUM_THREADS -u RANG_HEAVY_THREADS_SET RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 setsid nohup python3 ~/Github/rang/tools/heavy_lock.py run --slots 6 --mem 32 -- nice -n 19 ionice -c3 "$B/arm.sh" "$a" > "$R/$a/lock.out" 2>&1 < /dev/null &)
  sleep 1
done
