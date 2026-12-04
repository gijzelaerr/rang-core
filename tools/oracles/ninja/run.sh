#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #70: the Stimela Ninja chain recipe (recipes/rang_ninja.py, arm S)
# against the four rang-core commands by hand (arm H) on A1 small, the MS of
# examples/ms-to-image (research/ninja-recipe.md).
# Usage: bash tools/oracles/ninja/run.sh RUN_DIR
# Needs a Linux venv at $VENV (default <checkout>/.venv) with this checkout's
# rang-core (extension built, extras imaging and casacure) and
# stimela-ninja==0.1.0, which does not import on Windows. CPU-light.
set -uo pipefail
root=$(cd "$(dirname "$0")/../../.." && pwd)
venv=${VENV:-$root/.venv}
export PATH="$venv/bin:$PATH"
run=$(realpath -m "$1")
if [ -e "$run" ]; then echo "$run exists; choose a fresh run directory" >&2; exit 1; fi
mkdir -p "$run/timing" "$run/logs" "$run/out" "$run/.code" "$run/gen"
git -C "$root" rev-parse HEAD > "$run/.code/head.txt"
git -C "$root" diff HEAD > "$run/.code/diff.patch"
(cd "$root" && git ls-files --others --exclude-standard | tar czf "$run/.code/untracked.tgz" -T -)
{ command -v rang-core ninja python
  python -c "import sys, importlib.metadata as m; print(sys.version.split()[0], 'stimela-ninja', m.version('stimela-ninja'), 'rang-core', m.version('rang-core'))"
} > "$run/out/environment.txt"

step() {  # a timed step; records the exit status, never stops the run
  local name=$1; shift
  echo "## $name"
  /usr/bin/time -f "%e %M %x" -o "$run/timing/$name.txt" "$@" > "$run/logs/$name.log" 2>&1
  local code; code=$(tail -1 "$run/timing/$name.txt" | awk '{print $3}')
  echo "   exit $code"
  return "$code"
}
receipts() {  # stage:exit of each receipt, by start second
  python - "$1" <<'PY'
import json, sys
from pathlib import Path
rs = [json.loads(p.read_text()) for p in sorted(Path(sys.argv[1], "receipts").glob("*.rang-receipt.json"))]
print(" ".join(f"{r['stage']}:{r['exit']}" for r in sorted(rs, key=lambda r: r["started_utc"])))
PY
}

# A1 small (research/a1-simtruth.md), as tools/e2e/run.py writes it.
step generate python "$root/examples/a1_simtruth.py" generate small "$run/gen" --workers 2
cp "$root/examples/ms-to-image/config.yaml" "$root/examples/ms-to-image/strategy.yaml" "$run/"
config=$run/config.yaml
name=a1-small.ms
for arm in S H S2 F1 F2; do mkdir -p "$run/$arm"; cp -a "$run/gen/$name" "$run/$arm/$name"; done
(cd "$run" && for arm in S H; do
   find "$arm/$name" -type f -print0 | sort -z | xargs -0 sha256sum | sed "s#^\([0-9a-f]*\)  $arm/#\1  #"
   done | sort | uniq -c | awk '$1 != 2 {bad=1} END {print (bad ? "inputs differ" : "inputs identical")}') > "$run/out/inputs.txt"
status=0
step config-check rang-core --no-receipt config check "$config" "$run/H/$name" || status=1

# Arm S: the recipe. Arm H: the four commands, the argv the cabs build.
(cd "$run/S" && step S-ninja ninja run "$root/recipes/rang_ninja.py:chain" \
    --config "$config" --ms "$run/S/$name") || status=1
for verb in flag calibrate apply image; do
  (cd "$run/H" && step "H-$verb" rang-core "$verb" "$config" "$run/H/$name") || status=1
done
step compare python "$root/tools/oracles/w5/compare.py" \
  "$run/S/$name" "$run/H/$name" "$run/out/compare.json" || status=1
cat "$run/logs/compare.log"

# Rerun: every stage skipped, exit 0, no output file changed.
snap() { (cd "$1" && find "$name" "$name.rang-run/image" "$name.rang-run/calibrate" -type f \
          ! -name table.lock -print0 | sort -z | xargs -0 sha256sum); }
snap "$run/S" > "$run/out/S-before-rerun.sha256"
(cd "$run/S" && step S-ninja-rerun ninja run "$root/recipes/rang_ninja.py:chain" \
    --config "$config" --ms "$run/S/$name") || status=1
snap "$run/S" > "$run/out/S-after-rerun.sha256"
{ echo "receipts after rerun: $(receipts "$run/S/$name.rang-run")"
  grep -c "skipped" "$run/logs/S-ninja-rerun.log" | sed 's/^/log lines saying skipped: /'
  cmp -s "$run/out/S-before-rerun.sha256" "$run/out/S-after-rerun.sha256" \
    && echo "outputs unchanged by the rerun" || echo "outputs CHANGED by the rerun"
} > "$run/out/rerun.txt"
cat "$run/out/rerun.txt"

# --force through the recipe's cab: one stage again, by itself (S2).
(cd "$run/S2" && step S2-flag-force ninja run "$root/recipes/rang_ninja.py:flag" \
    --config "$config" --ms "$run/S2/$name" --run-dir "$run/S2/rd" --force) || status=1
echo "S2 receipts: $(receipts "$run/S2/rd")" > "$run/out/force.txt"

# F1: image fails (exit 1, gemclean missing): the recipe must fail.
sed 's#^image:#image:\n  gemclean: /nonexistent/gemclean#' "$config" > "$run/F1.yaml"
(cd "$run/F1" && step F1-ninja ninja run "$root/recipes/rang_ninja.py:chain" \
    --config "$run/F1.yaml" --ms "$run/F1/$name")
echo "F1 exit $? receipts: $(receipts "$run/F1/$name.rang-run")" > "$run/out/fail.txt"
# F2: flag refused (exit 2, no such field): later steps must not start.
sed 's#^  fcal: \[J1939-6342\]#  fcal: [NO-SUCH-FIELD]#' "$config" > "$run/F2.yaml"
(cd "$run/F2" && step F2-ninja ninja run "$root/recipes/rang_ninja.py:chain" \
    --config "$run/F2.yaml" --ms "$run/F2/$name")
echo "F2 exit $? receipts: $(receipts "$run/F2/$name.rang-run")" >> "$run/out/fail.txt"
cat "$run/out/fail.txt"

for f in "$run"/timing/*.txt; do printf '%s %s\n' "$(basename "$f" .txt)" "$(tail -1 "$f")"; done > "$run/out/steps.txt"
echo "done: $run (status $status)"
exit $status
