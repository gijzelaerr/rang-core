#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #70 (research/ninja-recipe.md): the Stimela Ninja chain recipe
# (recipes/rang_ninja.py, arm S) against the four rang-core commands by hand
# (arm H) on A1 small, the MS of examples/ms-to-image. Then the recipe again
# (every stage skipped, no output file changed), one cab alone with --force, a
# stage that fails (exit 1) and its resume after the repair, a refusal (exit
# 2) at the first stage and at a later one, and the recipe without its `after`
# edges under four workers.
# Usage: bash tools/oracles/ninja/run.sh RUN_DIR
# Needs Linux (GNU coreutils, sed and time; on Windows, WSL: Stimela Ninja
# does not import there) and a venv at $VENV (default <checkout>/.venv) with
# this checkout's rang-core (extension built) and the extras stimela-ninja,
# casacure and test. CPU-light, under a minute; not a timing run.
set -uo pipefail
root=$(cd "$(dirname "$0")/../../.." && pwd)
venv=${VENV:-$root/.venv}
export PATH="$venv/bin:$PATH"
run=$(realpath -m "$1")
recipe="$root/recipes/rang_ninja.py"
if [ -e "$run" ]; then echo "$run exists; choose a fresh run directory" >&2; exit 1; fi
mkdir -p "$run/timing" "$run/logs" "$run/out" "$run/.code" "$run/gen"
git -C "$root" rev-parse HEAD > "$run/.code/head.txt"
git -C "$root" diff HEAD > "$run/.code/diff.patch"
(cd "$root" && git ls-files --others --exclude-standard | tar czf "$run/.code/untracked.tgz" -T -)
{ command -v rang-core ninja gemclean python
  python -c "import sys, importlib.metadata as m; print(sys.version.split()[0], *(f'{p} {m.version(p)}' for p in ('rang-core', 'stimela-ninja', 'dosho', 'pydantic', 'casacure')))"
} > "$run/out/environment.txt"

status=0
step() {  # step NAME EXPECTED_EXIT COMMAND...: timed (wall s, peak KB, exit); non-zero on another exit status
  local name=$1 want=$2 code; shift 2
  /usr/bin/time -f "%e %M %x" -o "$run/timing/$name.txt" "$@" > "$run/logs/$name.log" 2>&1
  code=$(tail -1 "$run/timing/$name.txt" | awk '{print $3}')
  echo "$name $(tail -1 "$run/timing/$name.txt")" >> "$run/out/steps.txt"
  echo "## $name: $(tail -1 "$run/timing/$name.txt" | awk '{print $1 " s, exit " $3}') (expected $want)"
  [ "$code" = "$want" ]
}
check() {  # check TEXT COMMAND...: a named condition
  local text=$1; shift
  if "$@" > /dev/null 2>&1; then echo "   ok: $text"; else echo "   FAIL: $text"; status=1; fi
}
stages() {  # the stages' statuses in a run directory, e.g. "flag=done calibrate=failed"
  python - "$1/state.json" <<'PY'
import json, sys
s = json.load(open(sys.argv[1]))["stages"]
print(" ".join(f"{k}={s[k]['status']}" for k in ("flag", "calibrate", "apply", "image") if k in s))
PY
}
receipts() {  # stage:exit of each receipt, by start second, then by the time the file was written
  python - "$1" <<'PY'
import json, sys
from pathlib import Path
ps = Path(sys.argv[1], "receipts").glob("*.rang-receipt.json")
rs = sorted((json.loads(p.read_text())["started_utc"], p.stat().st_mtime_ns, p) for p in ps)
print(" ".join("{stage}:{exit}".format(**json.loads(p.read_text())) for _, _, p in rs))
PY
}
all_done="flag=done calibrate=done apply=done image=done"

# A1 small (research/a1-simtruth.md), as tools/e2e/run.py writes it.
step generate 0 python "$root/examples/a1_simtruth.py" generate small "$run/gen" --workers 2 || status=1
cp "$root/examples/ms-to-image/config.yaml" "$root/examples/ms-to-image/strategy.yaml" "$run/"
sha256sum "$run/config.yaml" "$run/strategy.yaml" "$recipe" "$root/recipes/rang-cabs.yaml" > "$run/out/inputs.sha256"
config=$run/config.yaml
name=a1-small.ms
for arm in S H S2 F R C W4 W1 E4; do mkdir -p "$run/$arm"; cp -a "$run/gen/$name" "$run/$arm/$name"; done
(cd "$run" && for arm in S H; do
   find "$arm/$name" -type f -print0 | sort -z | xargs -0 sha256sum | sed "s#^\([0-9a-f]*\)  $arm/#\1  #"
   done | sort | uniq -c | awk '$1 != 2 {bad=1} END {print (bad ? "inputs differ" : "inputs identical")}') > "$run/out/inputs.txt"
check "arms S and H start from identical files" grep -qx "inputs identical" "$run/out/inputs.txt"
step config-check 0 rang-core --no-receipt config check "$config" "$run/H/$name" || status=1

# Arm S: the recipe. Arm H: the four commands, the argv the cabs build. The
# same configuration, absolute paths, the default run directory.
(cd "$run/S" && step S-ninja 0 ninja run "$recipe:chain" --config "$config" --ms "$run/S/$name") || status=1
for verb in flag calibrate apply image; do
  (cd "$run/H" && step "H-$verb" 0 rang-core "$verb" "$config" "$run/H/$name") || status=1
done
step compare 0 python "$root/tools/oracles/w5/compare.py" \
  "$run/S/$name" "$run/H/$name" "$run/out/compare.json" || status=1
cat "$run/logs/compare.log"
check "S equals H: every gate of tools/oracles/w5/compare.py" grep -q '^{"gate1": true, "gate2a": true, "gate2b": true, "gate2c": true, "gate2d": true}$' "$run/logs/compare.log"

# The recipe again: every stage skipped, exit 0, no output file changed, and
# the stages of state.json unchanged (attempts, times and summaries; only the
# file's `updated` moves).
snap() { (cd "$1" && find "$name" "$name.rang-run/image" "$name.rang-run/calibrate" -type f \
          ! -name table.lock -print0 | sort -z | xargs -0 sha256sum); }
state_stages() { python -c "import json, sys; print(json.dumps(json.load(open(sys.argv[1]))['stages'], sort_keys=True))" "$1/state.json"; }
snap "$run/S" > "$run/out/S-before-rerun.sha256"
state_stages "$run/S/$name.rang-run" > "$run/out/stages-first.json"
(cd "$run/S" && step S-ninja-rerun 0 ninja run "$recipe:chain" --config "$config" --ms "$run/S/$name") || status=1
snap "$run/S" > "$run/out/S-after-rerun.sha256"
state_stages "$run/S/$name.rang-run" > "$run/out/stages-again.json"
check "second run: four stages skipped" [ "$(grep -c ', skipped$' "$run/logs/S-ninja-rerun.log")" = 4 ]
check "second run: no file of the MS, calibrate/ or image/ changed" cmp "$run/out/S-before-rerun.sha256" "$run/out/S-after-rerun.sha256"
check "second run: the stages of state.json unchanged" cmp "$run/out/stages-first.json" "$run/out/stages-again.json"
{ echo "receipts after rerun: $(receipts "$run/S/$name.rang-run")"
  grep -c ', skipped$' "$run/logs/S-ninja-rerun.log" | sed 's/^/log lines saying skipped: /'
  cmp -s "$run/out/S-before-rerun.sha256" "$run/out/S-after-rerun.sha256" \
    && echo "outputs unchanged by the rerun" || echo "outputs CHANGED by the rerun"
} > "$run/out/rerun.txt"

# --force through the recipe's cab: one finished stage again, by itself (S2).
(cd "$run/S2" && step S2-flag 0 ninja run "$recipe:flag" \
    --config "$config" --ms "$run/S2/$name" --run-dir "$run/S2/rd") || status=1
(cd "$run/S2" && step S2-flag-force 0 ninja run "$recipe:flag" \
    --config "$config" --ms "$run/S2/$name" --run-dir "$run/S2/rd" --force) || status=1
echo "S2 receipts: $(receipts "$run/S2/rd")" > "$run/out/force.txt"
check "one cab alone: flag ran twice, the second time with --force" [ "$(receipts "$run/S2/rd")" = "flag:0 flag:0" ]
check "one cab alone: --force did not skip the finished stage" [ "$(grep -c ', skipped$' "$run/logs/S2-flag-force.log")" = 0 ]

# A stage that fails (image exits 1: gemclean missing): the recipe fails after
# the three stages before it; with the configuration repaired it resumes at
# image.
sed 's#^image:#image:\n  gemclean: /nonexistent/gemclean#' "$config" > "$run/F/config.yaml"; cp "$run/strategy.yaml" "$run/F/"
(cd "$run/F" && step F-fail 1 ninja run "$recipe:chain" --config "$run/F/config.yaml" --ms "$run/F/$name") || status=1
check "failure: ninja names image and exit status 1" grep -q "step 'image' in recipe 'rang-chain' failed (returncode 1)" "$run/logs/F-fail.log"
check "failure: flag, calibrate and apply done, image failed" [ "$(stages "$run/F/$name.rang-run")" = "flag=done calibrate=done apply=done image=failed" ]
echo "F-fail: $(stages "$run/F/$name.rang-run"); receipts: $(receipts "$run/F/$name.rang-run")" > "$run/out/fail.txt"
cp "$config" "$run/F/config.yaml"
(cd "$run/F" && step F-resume 0 ninja run "$recipe:chain" --config "$run/F/config.yaml" --ms "$run/F/$name") || status=1
check "resume: three stages skipped, image run again" [ "$(grep -c ', skipped$' "$run/logs/F-resume.log")" = 3 ]
check "resume: image was failed" grep -q "image: running (was failed)" "$run/logs/F-resume.log"
check "resume: every stage done" [ "$(stages "$run/F/$name.rang-run")" = "$all_done" ]
echo "F-resume: $(stages "$run/F/$name.rang-run"); receipts: $(receipts "$run/F/$name.rang-run")" >> "$run/out/fail.txt"

# A refusal (exit 2 before anything is written): the recipe fails at flag.
printf 'schema: nonsense\n' > "$run/R/config.yaml"
(cd "$run/R" && step R-refuse 1 ninja run "$recipe:chain" --config "$run/R/config.yaml" --ms "$run/R/$name") || status=1
check "refusal: ninja names flag and exit status 2" grep -q "step 'flag' in recipe 'rang-chain' failed (returncode 2)" "$run/logs/R-refuse.log"
check "refusal: the MS is unchanged" diff -rq "$run/gen/$name" "$run/R/$name"
echo "R-refuse: receipts: $(receipts "$run/R/$name.rang-run")" >> "$run/out/fail.txt"

# A refusal at a later stage (calibrate, no such reference antenna): flag is
# done, apply and image never start; with the configuration repaired the
# chain resumes at calibrate.
sed 's/refant: m000/refant: nope/' "$config" > "$run/C/config.yaml"; cp "$run/strategy.yaml" "$run/C/"
(cd "$run/C" && step C-refuse 1 ninja run "$recipe:chain" --config "$run/C/config.yaml" --ms "$run/C/$name") || status=1
check "refusal at calibrate: ninja names calibrate and exit status 2" grep -q "step 'calibrate' in recipe 'rang-chain' failed (returncode 2)" "$run/logs/C-refuse.log"
check "refusal at calibrate: flag done, apply and image not started" [ "$(stages "$run/C/$name.rang-run")" = "flag=done" ]
echo "C-refuse: $(stages "$run/C/$name.rang-run"); receipts: $(receipts "$run/C/$name.rang-run")" >> "$run/out/fail.txt"
cp "$config" "$run/C/config.yaml"
(cd "$run/C" && step C-resume 0 ninja run "$recipe:chain" --config "$run/C/config.yaml" --ms "$run/C/$name") || status=1
check "resume after the refusal: flag skipped, every stage done" [ "$(grep -c ', skipped$' "$run/logs/C-resume.log") $(stages "$run/C/$name.rang-run")" = "1 $all_done" ]

# Why the `after` edges: the shipped recipe with its edges removed (built from
# it in memory, no second copy) runs its four commands at once under four
# workers and fails; at one worker, the default, it runs; the shipped recipe
# under four workers runs in order.
cat > "$run/noafter.py" <<EOF
import importlib.util
spec = importlib.util.spec_from_file_location("rang_ninja", "$recipe")
shipped = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shipped)
steps = [s.model_copy(update={"after": []}) for s in shipped.chain.steps]
chain = shipped.chain.model_copy(update={"steps": steps})
EOF
(cd "$run/W4" && SHINOBI_EXECUTION__MAX_WORKERS=4 step W4-noafter 1 ninja run "$run/noafter.py:chain" --config "$config" --ms "$run/W4/$name") || status=1
check "no edges, 4 workers: commands refused as concurrent" grep -q "is in use by another rang-core command" "$run/logs/W4-noafter.log"
(cd "$run/W1" && SHINOBI_EXECUTION__MAX_WORKERS=1 step W1-noafter 0 ninja run "$run/noafter.py:chain" --config "$config" --ms "$run/W1/$name") || status=1
check "no edges, 1 worker: every stage done" [ "$(stages "$run/W1/$name.rang-run")" = "$all_done" ]
(cd "$run/E4" && SHINOBI_EXECUTION__MAX_WORKERS=4 step E4-after 0 ninja run "$recipe:chain" --config "$config" --ms "$run/E4/$name") || status=1
check "edges, 4 workers: every stage done" [ "$(stages "$run/E4/$name.rang-run")" = "$all_done" ]

echo "done: $run (status $status)"
exit $status
