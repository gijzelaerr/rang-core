#!/bin/bash
# SPDX-License-Identifier: MIT
# selfcal-strategy amendment 7: the build at the nash tree's HEAD (at or after
# b3e7bd80, holding the -start-model fix 6a5fe95f), then resume_chain.sh
# (smoke, budget, the five arms). The f630776f wheel and venv are kept with a
# suffix. Run under one hold:
#   heavy_lock.py run --slots 6 --mem 32 -- nice -n 19 ionice -c3 rebuild_chain.sh
set -euo pipefail
B=$HOME/Build/tmp/20261130-selfcal-strategy
T=$HOME/Worktrees/rang/selfcal-strategy
R=$HOME/rang-data/outputs/20261130-selfcal-strategy
cd "$T"
git merge-base --is-ancestor 6a5fe95f HEAD
git merge-base --is-ancestor b3e7bd80 HEAD
test -z "$(git status --porcelain)"
while pgrep -f scorer_test.sh > /dev/null; do sleep 30; done
echo "start $(date -Is) $(git rev-parse HEAD)"; quota -s | tail -1
test -d "$B/wheel-f630776f" || mv "$B/wheel" "$B/wheel-f630776f"
test -d "$B/venv-run-f630776f" || mv "$B/venv-run" "$B/venv-run-f630776f"
rm -rf "$B/wheel" "$B/venv-run" "$B/smoke" "$B/smoke-kept" "$B/scorer-test"
rm -f "$R/sources.json" "$R/sources.sha256"
CARGO_BUILD_JOBS=6 /usr/bin/time -v -o "$B/wheel.time" python3 tools/wheel/build.py "$B/wheel"
cd "$B"
uv venv -q -p 3.12 venv-run
UV_INDEX_URL=https://pypi.org/simple uv pip install -q -p venv-run/bin/python wheel/dist/*.whl scipy astropy
cp venv-run/lib/python3.12/site-packages/rang/_core.abi3.so "$T/python/rang/_core.abi3.so"
h=$(venv-run/bin/gemclean -h 2>&1 || true)
grep -q start-model <<<"$h"
cat wheel/source-commit.txt wheel/sha256.txt
exec bash "$T/research/results/selfcal-strategy/resume_chain.sh"
