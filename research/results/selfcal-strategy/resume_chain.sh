#!/bin/bash
# SPDX-License-Identifier: MIT
# selfcal-strategy: resume of build_chain.sh after it stopped at its help check
# (gemclean prints -h to stderr; amendment 4). Keeps the wheel f630776f and
# venv-run as built. Order: the source list from D's final image, the smoke,
# venv-run.ready, then the five arms queued. Run under one hold:
#   heavy_lock.py run --slots 6 --mem 32 -- nice -n 19 ionice -c3 resume_chain.sh
set -euo pipefail
export RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 RANG_HEAVY_LEND_MAX=0.6
export RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy
B=$HOME/Build/tmp/20261130-selfcal-strategy
T=$HOME/Worktrees/rang/selfcal-strategy
R=$HOME/rang-data/outputs/20261130-selfcal-strategy
D=$HOME/rang-data/outputs/uhf-gate-20261126/D/1752418159.ms.rang-run/selfcal/ILTJ153010/final
grep -q f630776f "$B/wheel/source-commit.txt"
h=$("$B/venv-run/bin/gemclean" -h 2>&1 || true)
grep -q start-model <<<"$h"
test ! -f "$B/venv-run.ready"
test ! -e "$R/A0/cut.ms.rang-run"
cd "$T"
"$B/venv-run/bin/python" research/results/selfcal-strategy/score.py sources "$D" "$R/sources.json"
{ date -Is; sha256sum "$R/sources.json"; } > "$R/sources.sha256"
/usr/bin/time -v -o "$B/smoke.time" bash research/results/selfcal-strategy/smoke.sh > "$B/smoke.out" 2>&1
touch "$B/venv-run.ready"
for a in A0 A3 A4 A6 Ac; do
  (env -u RANG_HEAVY_LOCK_HELD -u RAYON_NUM_THREADS -u OMP_NUM_THREADS -u MKL_NUM_THREADS -u OPENBLAS_NUM_THREADS -u RANG_HEAVY_THREADS_SET setsid nohup python3 ~/Github/rang/tools/heavy_lock.py run --slots 6 --mem 32 -- nice -n 19 ionice -c3 "$T/research/results/selfcal-strategy/arm.sh" "$a" > "$R/$a/lock.out" 2>&1 < /dev/null &)
  sleep 1
done
echo "arms queued $(date -Is)"
