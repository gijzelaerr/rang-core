#!/usr/bin/env bash
# Issue #448 on nash. bx.sh src | build ARM | venv ARM | checks
set -uo pipefail
B=/home/gijs/Build/tmp/20261210-boxfilter-small
R=/home/gijs/rang-data/outputs/20261210-boxfilter-small
LOCK="python3 /home/gijs/Github/rang/tools/heavy_lock.py run"
export RUSTUP_TOOLCHAIN=1.93.1 UV_INDEX_URL=https://pypi.org/simple CARGO_BUILD_JOBS=4
T=$R/build-times.tsv; [ -f "$T" ] || printf 'what\tseconds\trc\n' > "$T"
timed() { local name=$1; shift; local s e rc=0; s=$(date +%s.%N)
  "$@" > "$R/logs/$name.log" 2>&1 || rc=$?; e=$(date +%s.%N)
  printf '%s\t%.1f\t%s\n' "$name" "$(python3 -c "print($e - $s)")" "$rc" >> "$T"
  echo "$(date -Is) $name rc $rc"; return $rc; }
mkdir -p "$R/logs"
case $1 in
src)
  for a in main branch hist; do mkdir "$B/src-$a" && tar -xzf "$B/src-main.tar.gz" -C "$B/src-$a"; done
  cp "$B/branch-sumthreshold.rs" "$B/src-branch/core/src/sumthreshold.rs"
  cp "$B/sumthreshold.rs" "$B/src-hist/core/src/sumthreshold.rs" ;;
build)
  timed "build-$2" $LOCK --slots 4 --mem 8 -- nice -n 19 ionice -c3 \
    bash -c "cd $B/src-$2 && python3 tools/wheel/build.py $B/wheels-$2" ;;
venv)
  uv venv -q --python 3.12 "$B/venv-$2"
  w=$(find "$B/wheels-$2" -name '*.whl' | head -1)
  uv pip install -q --python "$B/venv-$2/bin/python" "$w" pyyaml
  echo "$2 $(sha256sum "$w")" >> "$R/wheel-hashes.txt" ;;
checks)
  cd "$B/src-branch/core"
  export CARGO_TARGET_DIR=$B/target-checks
  timed fmt cargo fmt --check
  timed clippy $LOCK --slots 4 --mem 8 -- nice -n 19 ionice -c3 cargo clippy --all-targets -- -D warnings
  timed test $LOCK --slots 4 --mem 8 -- nice -n 19 ionice -c3 cargo test --release
  ;;
*) echo "unknown $1"; exit 2 ;;
esac
echo "$(date -Is) done $*"
