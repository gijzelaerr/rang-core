#!/bin/bash
# research/beam-band-131.md: build main in the run root, then the eight runs,
# one at a time, each in its own shared hold. Run detached on nash:
#   setsid nohup bash nash.sh build|runs > LOG 2>&1 &
set -u
export UV_LINK_MODE=copy
R=/home/gijs/rang-data/outputs/20261214-beam-band-131
SRC=$R/src
LOCK="python3 /home/gijs/Github/rang/tools/heavy_lock.py run --slots 10 --mem 32 --"
SHA=879c179c0608a58c84b293bb813acbe811fcebc8

build() {
  set -e
  git clone -q https://github.com/gijzelaerr/rang-core.git "$SRC"
  cd "$SRC"
  git checkout -q "$SHA"
  uv venv -q --python 3.14 .venv
  uv pip install -q --python .venv/bin/python --index-url https://pypi.org/simple \
    -r pyproject.toml maturin==1.16.0 pyyaml astropy
  $LOCK nice -n 19 ionice -c3 env VIRTUAL_ENV="$PWD/.venv" \
    .venv/bin/python -m maturin develop --release --locked --uv -q
  .venv/bin/python -c "import rang; print(rang.__version__)"
  git rev-parse HEAD
  echo BUILD-DONE
}

one() { # name, extra_args JSON list or ""
  local name=$1 extra=$2 out=$R/runs/$1
  [ -e "$out/bench.json" ] && return 0
  # dev_bench.py makes --out itself and refuses an existing one: logs beside it
  { date -Is; uptime; python3 /home/gijs/Github/rang/tools/heavy_lock.py status; } > "$out.before.txt" 2>&1
  local set_args=()
  [ -n "$extra" ] && set_args=(--set "image.extra_args=$extra")
  (cd "$SRC" && $LOCK nice -n 19 ionice -c3 .venv/bin/python tools/dev_bench.py dev-img-3k \
    --rang-core "$SRC/.venv/bin/rang-core" --threads 10 --d-cfg "$R/cfg" \
    --out "$out" "${set_args[@]}") > "$out.bench.log" 2>&1
  echo "$name rc=$?"
  { date -Is; uptime; python3 /home/gijs/Github/rang/tools/heavy_lock.py status; } > "$out.after.txt" 2>&1
}

runs() {
  one off-n2 '["-nmiter","2"]'
  one on-n2 '["-beam-band","-nmiter","2"]'
  one off-1 ''
  one on-2 '["-beam-band"]'
  one on-3 '["-beam-band"]'
  one off-4 ''
  one off-5 ''
  one on-6 '["-beam-band"]'
  echo RUNS-DONE
}

"$@"
