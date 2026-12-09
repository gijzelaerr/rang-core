#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #445: build the thin and thin+PGO wheel arms on nash.
# arms.sh SRC-NAME COMMIT | build ARM SRC | pgo SRC | venv ARM
set -euo pipefail
B=$HOME/Build/tmp/20261209-cal-layout
export RUSTUP_TOOLCHAIN=1.93.1 UV_INDEX_URL=https://pypi.org/simple CARGO_BUILD_JOBS=4
PROFDATA=$HOME/.rustup/toolchains/1.93.1-x86_64-unknown-linux-gnu/lib/rustlib/x86_64-unknown-linux-gnu/bin/llvm-profdata
mkdir -p "$B/logs"; T=$B/build-times.tsv
[ -f "$T" ] || printf 'what\tseconds\trc\n' > "$T"
timed() { local name=$1; shift; local s e rc=0; s=$(date +%s.%N)
  "$@" > "$B/logs/$name.log" 2>&1 || rc=$?; e=$(date +%s.%N)
  printf '%s\t%.1f\t%s\n' "$name" "$(python3 -c "print($e - $s)")" "$rc" >> "$T"
  echo "$(date -Is) $name rc $rc"; return $rc; }
maturin_rel() {  # maturin_rel SRC OUT EXTRA_RUSTFLAGS: as build.py (release, thin LTO)
  local src=$1 out=$2; shift 2; mkdir -p "$out/dist"
  (cd "$src" && RUSTFLAGS="-C target-cpu=x86-64 $*" CARGO_TARGET_DIR="$out/target" \
    uv tool run --from maturin==1.16.0 maturin build --release --locked \
    --out "$out/dist" --interpreter python3)
  rm -rf "$out/target"; }
case $1 in
src) rm -rf "$B/src-$2"; mkdir -p "$B/src-$2"
  git -C ~/Github/rang fetch -q origin
  git -C ~/Github/rang archive "$3" | tar -x -C "$B/src-$2"; echo "$3" > "$B/src-$2/COMMIT" ;;
build) rm -rf "$B/wheels/$2"; timed "build-$2" bash -c "cd $B/src-$3 && python3 tools/wheel/build.py $B/wheels/$2" ;;
pgo)  # thin LTO + profile trained on tools/e2e/run.py (A1 small), as #421's pgo-e2e but thin
  S=$B/src-$2; P=$B/pgo-$2; rm -rf "$P"; mkdir -p "$P/raw"
  timed "build-pgogen-$2" maturin_rel "$S" "$P/gen" "-Cprofile-generate=$P/raw-unused"
  rm -rf "$B/venv-pgogen-$2"; uv venv -q --python 3.12 "$B/venv-pgogen-$2"
  uv pip install -q --python "$B/venv-pgogen-$2/bin/python" "$(ls "$P"/gen/dist/*.whl)"
  timed "train-$2" env LLVM_PROFILE_FILE="$P/raw/%p-%m.profraw" "$B/venv-pgogen-$2/bin/python" \
    "$S/tools/e2e/run.py" "$P/e2e-run" --rang-core "$B/venv-pgogen-$2/bin/rang-core" --installed
  timed "merge-$2" "$PROFDATA" merge -o "$P/e2e.profdata" "$P/raw"
  mkdir -p "$B/wheels"; rm -rf "$B/wheels/pgo"
  timed "build-pgouse-$2" maturin_rel "$S" "$B/wheels/pgo" "-Cprofile-use=$P/e2e.profdata -Cllvm-args=-pgo-warn-missing-function"
  "$PROFDATA" show --topn=60 --all-functions=false "$P/e2e.profdata" > "$P/topn.txt" 2>&1 || true
  rm -rf "$P/raw" "$P/e2e-run" ;;
venv) rm -rf "$B/venv-$2"; uv venv -q --python 3.12 "$B/venv-$2"
  uv pip install -q --python "$B/venv-$2/bin/python" "$(ls "$B"/wheels/$2/dist/*.whl)" pyyaml
  w=$(ls "$B"/wheels/$2/dist/*.whl); echo "$2 $(sha256sum "$w")" >> "$B/wheel-hashes.txt" ;;
*) echo "unknown $1"; exit 2 ;;
esac
echo "done $*"
