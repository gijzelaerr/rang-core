#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #421 (research/lto-pgo.md): build the wheel arms on nash.
# thin  = main 5e28eafb, tools/wheel/build.py (release profile, thin LTO)
# fat   = branch lto-pgo, tools/wheel/build.py (wheel profile, fat LTO)
# pgo-e2e = fat + -Cprofile-use, trained on tools/e2e/run.py (A1 small)
# pgo-smoke = fat + -Cprofile-use, trained on dev_bench dev-smoke
set -euo pipefail
B=$HOME/Build/tmp/20261209-lto-pgo
W=$HOME/Worktrees/rang/lto-pgo
M=$B/src-main
export RUSTUP_TOOLCHAIN=1.93.1
export UV_INDEX_URL=https://pypi.org/simple
export CARGO_BUILD_JOBS=${CARGO_BUILD_JOBS:-16}
PROFDATA=$HOME/.rustup/toolchains/1.93.1-x86_64-unknown-linux-gnu/lib/rustlib/x86_64-unknown-linux-gnu/bin/llvm-profdata
T=$B/build-times.tsv
[ -f "$T" ] || printf 'what\tseconds\trc\n' > "$T"
timed() {
  local name=$1; shift
  local s e rc=0
  s=$(date +%s.%N)
  "$@" > "$B/logs/$name.log" 2>&1 || rc=$?
  e=$(date +%s.%N)
  printf '%s\t%.1f\t%s\n' "$name" "$(python3 -c "print($e - $s)")" "$rc" >> "$T"
  echo "$(date -Is) $name rc $rc"
  return $rc
}
mkvenv() {  # mkvenv ARM WHEEL
  rm -rf "$B/venv-$1"
  uv venv -q --python 3.12 "$B/venv-$1"
  uv pip install -q --python "$B/venv-$1/bin/python" "$2"
}
so_sha() { python3 - "$1" <<'PY'
import hashlib, sys, zipfile
z = zipfile.ZipFile(sys.argv[1])
n = [x for x in z.namelist() if x.endswith(".so")][0]
print(hashlib.sha256(z.read(n)).hexdigest(), n)
PY
}
maturin_pgo() {  # maturin_pgo OUT EXTRA_RUSTFLAGS  (as build.py, clean target)
  local out=$1; shift
  mkdir -p "$out/dist"
  (cd "$W" && RUSTFLAGS="-C target-cpu=x86-64 $*" CARGO_TARGET_DIR="$out/target" \
    uv tool run --from maturin==1.16.0 maturin build --profile wheel --locked \
    --out "$out/dist" --interpreter python3)
  rm -rf "$out/target"
}

stage=$1
case $stage in
venvs)
  mkvenv thin "$(ls "$B"/wheels/thin-1/dist/*.whl)"
  mkvenv fat "$(ls "$B"/wheels/fat-1/dist/*.whl)"
  ;;
lto4)  # booked at 4 slots: 4 cargo jobs, as on a 4-vCPU GitHub runner
  export CARGO_BUILD_JOBS=4
  for i in 1 2 3; do
    rm -rf "$B/wheels/thin-j4-$i" "$B/wheels/fat-j4-$i"
    timed "build-thin-j4-$i" bash -c "cd $M && python3 tools/wheel/build.py $B/wheels/thin-j4-$i"
    timed "build-fat-j4-$i" bash -c "cd $W && python3 tools/wheel/build.py $B/wheels/fat-j4-$i"
  done
  for d in "$B"/wheels/*; do
    w=$(ls "$d"/dist/*.whl); echo "$(basename "$d") $(stat -c %s "$w") $(so_sha "$w")"
  done | tee "$B/wheel-hashes.txt"
  ;;
pgo-gen)
  export CARGO_BUILD_JOBS=4
  rm -rf "$B/pgo"; mkdir -p "$B/pgo"
  timed build-pgo-gen maturin_pgo "$B/pgo/gen" "-Cprofile-generate=$B/pgo/raw-unused"
  mkvenv pgo-gen "$(ls "$B"/pgo/gen/dist/*.whl)"
  ;;
pgo-train)  # booked at 8 slots
  for i in 1 2; do
    rm -rf "$B/pgo/raw-e2e-$i" "$B/pgo/e2e-run-$i"; mkdir -p "$B/pgo/raw-e2e-$i"
    timed "train-e2e-$i" env LLVM_PROFILE_FILE="$B/pgo/raw-e2e-$i/%p-%m.profraw" \
      "$B/venv-pgo-gen/bin/python" "$W/tools/e2e/run.py" "$B/pgo/e2e-run-$i" \
      --rang-core "$B/venv-pgo-gen/bin/rang-core" --installed
    timed "merge-e2e-$i" "$PROFDATA" merge -o "$B/pgo/e2e-$i.profdata" "$B/pgo/raw-e2e-$i"
  done
  rm -rf "$B/pgo/raw-smoke" "$B/pgo/smoke-run"; mkdir -p "$B/pgo/raw-smoke"
  timed train-smoke env LLVM_PROFILE_FILE="$B/pgo/raw-smoke/%p-%m.profraw" \
    "$B/venv-pgo-gen/bin/python" "$W/tools/dev_bench.py" dev-smoke \
    --rang-core "$B/venv-pgo-gen/bin/rang-core" --threads 8 --out "$B/pgo/smoke-run"
  timed merge-smoke "$PROFDATA" merge -o "$B/pgo/smoke.profdata" "$B/pgo/raw-smoke"
  ;;
pgo-use)
  export CARGO_BUILD_JOBS=4
  W2="-Cllvm-args=-pgo-warn-missing-function"
  timed build-pgo-e2e maturin_pgo "$B/pgo/use-e2e" "-Cprofile-use=$B/pgo/e2e-1.profdata $W2"
  [ -f "$B/pgo/smoke.profdata" ] && timed build-pgo-smoke maturin_pgo "$B/pgo/use-smoke" "-Cprofile-use=$B/pgo/smoke.profdata $W2"
  timed build-pgo-e2e-b maturin_pgo "$B/pgo/use-e2e-b" "-Cprofile-use=$B/pgo/e2e-2.profdata $W2"
  timed build-pgo-e2e-c maturin_pgo "$B/pgo/use-e2e-c" "-Cprofile-use=$B/pgo/e2e-1.profdata $W2"
  {
    sha256sum "$B"/pgo/*.profdata; ls -l "$B"/pgo/*.profdata
    for d in gen use-e2e use-e2e-b use-e2e-c use-smoke; do
      w=$(ls "$B/pgo/$d"/dist/*.whl 2>/dev/null) || continue; echo "$d $(stat -c %s "$w") $(so_sha "$w")"
    done
    for p in "$B"/pgo/*.profdata; do echo "== $p"; "$PROFDATA" show --topn=25 "$p" | tail -30; done
  } > "$B/pgo-hashes.txt" 2>&1
  mkvenv pgo-e2e "$(ls "$B"/pgo/use-e2e/dist/*.whl)"
  [ -d "$B/pgo/use-smoke" ] && mkvenv pgo-smoke "$(ls "$B"/pgo/use-smoke/dist/*.whl)"
  ;;
*) echo "unknown stage $stage"; exit 2 ;;
esac
echo "done $stage"
