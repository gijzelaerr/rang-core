#!/usr/bin/env bash
# native-oracles: two rang wheels from one commit on nash, the distributable
# baseline (target-cpu x86-64, as #65's wheel) and target-cpu=native, each in its
# own venv with #65's packages (python-casacore, astropy, scipy; public PyPI).
set -euo pipefail
W=/home/gijs/Worktrees/rang/native-oracles
O=/home/gijs/rang-data/oracles/rang-nash
export CARGO_BUILD_JOBS=${CARGO_BUILD_JOBS:-6} UV_INDEX_URL=https://pypi.org/simple
mkdir -p "$O"
git -C "$W" fetch -q origin && git -C "$W" checkout -q "${COMMIT:?}"
git -C "$W" rev-parse HEAD
for kind in baseline native; do
  out=$O/wheel-$kind
  rm -rf "$out"
  if [ $kind = native ]; then extra=(--target-cpu native); else extra=(); fi
  ( cd "$W" && /usr/bin/time -v -o "$O/time-wheel-$kind.txt" python3 tools/wheel/build.py "$out" "${extra[@]}" )
  rm -rf "$O/venv-$kind"
  uv venv -q -p 3.12 "$O/venv-$kind"
  uv pip install -q -p "$O/venv-$kind/bin/python" "$out"/dist/*.whl python-casacore astropy scipy
  "$O/venv-$kind/bin/python" -c 'import rang, rang._core; print(rang.__version__)'
  uv pip freeze -p "$O/venv-$kind/bin/python" > "$O/venv-$kind.freeze.txt"
done
rustc +1.93.1 --print cfg -C target-cpu=native | grep target_feature | tr '\n' ' ' > "$O/native-target-features.txt"
rustc +1.93.1 --print target-cpus | grep -i native >> "$O/native-target-features.txt" || true
echo BUILD-DONE
