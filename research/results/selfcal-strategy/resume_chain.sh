#!/bin/bash
# SPDX-License-Identifier: MIT
# selfcal-strategy: resume of build_chain.sh after it stopped at its help check
# (gemclean prints -h to stderr; amendment 4). Keeps the wheel f630776f and
# venv-run as built. Order (amendments 4 and 5): the arms' DATA and
# CORRECTED_1GC linked to the cut's, the source list from D's final image, the
# smoke, the shared files' hashes, the arms' disk projected from the smoke,
# the smoke removed, venv-run.ready, then as many arms queued (A0 first) as
# the run root's cap allows. Run under one hold:
#   heavy_lock.py run --slots 6 --mem 32 -- nice -n 19 ionice -c3 resume_chain.sh
set -euo pipefail
export RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 RANG_HEAVY_LEND_MAX=0.6
export RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy
CAP_GB=${CAP_GB:-426}  # coordinator 2026-11-30: the root (326 G then) grows by at most ~100 G
B=$HOME/Build/tmp/20261130-selfcal-strategy
T=$HOME/Worktrees/rang/selfcal-strategy
R=$HOME/rang-data/outputs/20261130-selfcal-strategy
D=$HOME/rang-data/outputs/uhf-gate-20261126/D/1752418159.ms.rang-run/selfcal/ILTJ153010/final
PY=$B/venv-tools/bin/python
SH=$T/research/results/selfcal-strategy
git -C "$T" merge-base --is-ancestor 6a5fe95f "$(cat "$B/wheel/source-commit.txt")"  # amendment 7 (was f630776f)
h=$("$B/venv-run/bin/gemclean" -h 2>&1 || true)
grep -q start-model <<<"$h"
test ! -f "$B/venv-run.ready"
for a in A0 A3 A4 A6 Ac; do test ! -e "$R/$a/cut.ms.rang-run"; done
echo "start $(date -Is)"; quota -s | tail -1
"$PY" "$SH/share_inputs.py" link "$R/cut/cut.ms" "$R"/{A0,A3,A4,A6,Ac}/cut.ms
cd "$T"
"$B/venv-run/bin/python" "$SH/score.py" sources "$D" "$R/sources.json"
{ date -Is; sha256sum "$R/sources.json"; } > "$R/sources.sha256"
/usr/bin/time -v -o "$B/smoke.time" bash "$SH/smoke.sh" > "$B/smoke.out" 2>&1
"$PY" "$SH/share_inputs.py" hash "$R/cut/cut.ms" "$R/shared-before.json"
# Projected growth per arm: the larger smoke arm, scaled by the rows.
rows=$(sed -n 's/^smoke rows //p' "$B/smoke.out")
S=$B/smoke
K=$B/smoke-kept
grow_kb=0
for a in A0 Ac; do
  g=$(( $(cat "$S/$a/du-after") - $(cat "$S/$a/du-before") ))
  [ "$g" -gt "$grow_kb" ] && grow_kb=$g
done
per_gb=$(( grow_kb * 878850 / rows / 1048576 + 1 ))
mkdir -p "$K"
cp "$S"/*.json "$K/"
for a in A0 Ac; do
  for f in du-before du-after run.out; do cp "$S/$a/$f" "$K/$a-$f"; done
  cp "$S/$a/cut.ms.rang-run/selfcal/summary.json" "$K/$a-summary.json" || true
done
rm -rf "$S"
root_gb=$(( $(du -sk "$R" | cut -f1) / 1048576 + 1 ))
n=$(( (CAP_GB - root_gb) / per_gb ))
[ "$n" -gt 5 ] && n=5
echo "smoke rows $rows, growth per arm ${per_gb} G (projected), root ${root_gb} G, cap ${CAP_GB} G: $n arms" | tee "$R/budget.txt"
[ "$n" -ge 1 ]
touch "$B/venv-run.ready"
i=0
for a in A0 A3 A4 A6 Ac; do
  [ "$i" -lt "$n" ] || { echo "held $a (disk cap)" | tee -a "$R/budget.txt"; continue; }
  (env -u RANG_HEAVY_LOCK_HELD -u RAYON_NUM_THREADS -u OMP_NUM_THREADS -u MKL_NUM_THREADS -u OPENBLAS_NUM_THREADS -u RANG_HEAVY_THREADS_SET setsid nohup python3 ~/Github/rang/tools/heavy_lock.py run --slots 6 --mem 32 -- nice -n 19 ionice -c3 "$SH/arm.sh" "$a" > "$R/$a/lock.out" 2>&1 < /dev/null &)
  i=$((i + 1))
  sleep 1
done
echo "arms queued $(date -Is)"; quota -s | tail -1
