#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue 70 (research/stimela-ninja.md): recipes/rang_chain.py under Stimela
# Ninja (arm S) against the four rang-core commands by hand (arm H) on A1
# small with examples/ms-to-image/config.yaml, then a second run of the
# recipe (every stage skipped), a stage that fails (exit 1) and a refusal
# (exit 2), and the recipe without its `after` edges under four workers.
# Usage: bash tools/oracles/ninja/run.sh outputs/ninja-<date>-NN
# Needs, first on PATH, an environment with this checkout's rang-core and the
# extras stimela-ninja, casacure and test (Python 3.11 or newer, not Windows).
# CPU-light, under a minute; not a timing run.
set -uo pipefail
root=$(cd "$(dirname "$0")/../../.." && pwd)
run=$(realpath -m "$1")
recipe="$root/recipes/rang_chain.py:rang_chain"
if [ -e "$run" ]; then echo "$run exists; choose a fresh run directory" >&2; exit 1; fi
mkdir -p "$run/logs" "$run/out" "$run/.code"
git -C "$root" rev-parse HEAD > "$run/.code/head.txt"
git -C "$root" diff HEAD > "$run/.code/diff.patch"
(cd "$root" && git ls-files --others --exclude-standard | tar czf "$run/.code/untracked.tgz" -T -)
{ command -v rang-core ninja gemclean
  python -c "import sys, importlib.metadata as m; print(sys.version.split()[0], *(f'{p} {m.version(p)}' for p in ('rang-core', 'stimela-ninja', 'dosho', 'pydantic', 'casacure')))"
} > "$run/out/environment.txt"

status=0
step() {  # step NAME EXPECTED_EXIT COMMAND...: wall-timed; non-zero on another exit status
  local name=$1 want=$2 start code; shift 2
  start=$(date +%s%N)
  "$@" > "$run/logs/$name.log" 2>&1; code=$?
  local tenths=$(( ($(date +%s%N) - start) / 100000000 ))
  echo "$name $((tenths / 10)).$((tenths % 10)) $code" >> "$run/out/steps.txt"
  echo "## $(tail -1 "$run/out/steps.txt" | awk '{print $1 ": " $2 " s, exit " $3}') (expected $want)"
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

step generate 0 python "$root/examples/a1_simtruth.py" generate small "$run/gen" --workers 2 || status=1
cp "$root/examples/ms-to-image/config.yaml" "$root/examples/ms-to-image/strategy.yaml" "$run/"
sha256sum "$run/config.yaml" "$run/strategy.yaml" "$root/recipes/rang_chain.py" "$root/recipes/rang-cabs.yaml" > "$run/out/inputs.sha256"
for arm in S H F R; do mkdir -p "$run/$arm" && cp -r "$run/gen/a1-small.ms" "$run/$arm/"; done
step config-check 0 rang-core --no-receipt config check "$run/config.yaml" "$run/H/a1-small.ms" || status=1

# Arms S and H: the same configuration, absolute paths, the default run directory.
(cd "$run/S" && step S-ninja 0 ninja run "$recipe" --config "$run/config.yaml" --ms "$run/S/a1-small.ms") || status=1
for verb in flag calibrate apply image; do
  (cd "$run/H" && step "H-$verb" 0 rang-core "$verb" "$run/config.yaml" "$run/H/a1-small.ms") || status=1
done
step compare 0 python "$root/tools/oracles/w5/compare.py" "$run/S/a1-small.ms" "$run/H/a1-small.ms" "$run/out/compare.json" || status=1
cat "$run/logs/compare.log"
check "S equals H: every gate of tools/oracles/w5/compare.py" grep -q '^{"gate1": true, "gate2a": true, "gate2b": true, "gate2c": true, "gate2d": true}$' "$run/logs/compare.log"

# The recipe again: every stage skipped, the stages of state.json unchanged
# (attempts, times and summaries; only the file's `updated` moves).
state_stages() { python -c "import json, sys; print(json.dumps(json.load(open(sys.argv[1]))['stages'], sort_keys=True))" "$1/state.json"; }
state_stages "$run/S/a1-small.ms.rang-run" > "$run/out/stages-first.json"
(cd "$run/S" && step S-again 0 ninja run "$recipe" --config "$run/config.yaml" --ms "$run/S/a1-small.ms") || status=1
check "second run: four stages skipped" [ "$(grep -c ', skipped$' "$run/logs/S-again.log")" = 4 ]
state_stages "$run/S/a1-small.ms.rang-run" > "$run/out/stages-again.json"
check "second run: the stages of state.json unchanged" cmp "$run/out/stages-first.json" "$run/out/stages-again.json"

# A stage that fails (calibrate, no such reference antenna): the recipe fails
# and stops; with the configuration repaired it resumes at calibrate.
sed 's/refant: m000/refant: nope/' "$run/config.yaml" > "$run/F/config.yaml"; cp "$run/strategy.yaml" "$run/F/"
(cd "$run/F" && step F-fail 1 ninja run "$recipe" --config "$run/F/config.yaml" --ms "$run/F/a1-small.ms") || status=1
check "failure: ninja names calibrate and exit status 1" grep -q "step 'calibrate' in recipe 'rang-chain' failed (returncode 1)" "$run/logs/F-fail.log"
check "failure: flag done, calibrate failed, apply and image not started" [ "$(stages "$run/F/a1-small.ms.rang-run")" = "flag=done calibrate=failed" ]
cp "$run/config.yaml" "$run/F/config.yaml"
(cd "$run/F" && step F-resume 0 ninja run "$recipe" --config "$run/F/config.yaml" --ms "$run/F/a1-small.ms") || status=1
check "resume: flag skipped, calibrate run again" grep -q "calibrate: running (was failed)" "$run/logs/F-resume.log"
check "resume: every stage done" [ "$(stages "$run/F/a1-small.ms.rang-run")" = "flag=done calibrate=done apply=done image=done" ]

# A refusal (exit 2 before anything is written): the recipe fails at flag.
printf 'schema: nonsense\n' > "$run/R/config.yaml"
(cd "$run/R" && step R-refuse 1 ninja run "$recipe" --config "$run/R/config.yaml" --ms "$run/R/a1-small.ms") || status=1
check "refusal: ninja names flag and exit status 2" grep -q "step 'flag' in recipe 'rang-chain' failed (returncode 2)" "$run/logs/R-refuse.log"
check "refusal: the MS is unchanged" diff -rq "$run/gen/a1-small.ms" "$run/R/a1-small.ms"

# Why the `after` edges: the shipped recipe with its edges removed (built from
# it in memory, no second copy) runs its four commands at once under four
# workers and fails; at one worker, the default, it runs; the shipped recipe
# under four workers runs in order.
cat > "$run/noafter.py" <<EOF
import importlib.util
spec = importlib.util.spec_from_file_location("rang_chain", "$root/recipes/rang_chain.py")
shipped = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shipped)
steps = [s.model_copy(update={"after": []}) for s in shipped.rang_chain.steps]
rang_chain = shipped.rang_chain.model_copy(update={"steps": steps})
EOF
for arm in W4 W1 E4; do mkdir -p "$run/$arm" && cp -r "$run/gen/a1-small.ms" "$run/$arm/"; done
(cd "$run/W4" && SHINOBI_EXECUTION__MAX_WORKERS=4 step W4-noafter 1 ninja run "$run/noafter.py:rang_chain" --config "$run/config.yaml" --ms "$run/W4/a1-small.ms") || status=1
check "no edges, 4 workers: commands refused as concurrent" grep -q "is in use by another rang-core command" "$run/logs/W4-noafter.log"
(cd "$run/W1" && SHINOBI_EXECUTION__MAX_WORKERS=1 step W1-noafter 0 ninja run "$run/noafter.py:rang_chain" --config "$run/config.yaml" --ms "$run/W1/a1-small.ms") || status=1
check "no edges, 1 worker: every stage done" [ "$(stages "$run/W1/a1-small.ms.rang-run")" = "flag=done calibrate=done apply=done image=done" ]
(cd "$run/E4" && SHINOBI_EXECUTION__MAX_WORKERS=4 step E4-after 0 ninja run "$recipe" --config "$run/config.yaml" --ms "$run/E4/a1-small.ms") || status=1
check "edges, 4 workers: every stage done" [ "$(stages "$run/E4/a1-small.ms.rang-run")" = "flag=done calibrate=done apply=done image=done" ]

echo "done: $run (status $status)"
exit $status
