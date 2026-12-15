#!/usr/bin/env bash
# Build rang at the recipe commit (4eea9dff, the commit that ran the pilot) in the run root.
set -euo pipefail
. "$(dirname "$0")/env.sh"
cd "$R"
[ -d src ] || git clone -q "$HOME/Github/rang" src
git -C src checkout -q --detach "$COMMIT"
git -C src log -1 --format='src %H %cd'
cd src
[ -d .venv ] || uv venv -q -p 3.14 .venv
uv pip install -q -p .venv/bin/python --index-url https://pypi.org/simple numpy==2.5.4 scipy maturin==1.16.0
export VIRTUAL_ENV=$R/src/.venv PATH=$R/src/.venv/bin:$PATH RUSTUP_TOOLCHAIN=1.93
$LOCK --slots 8 --mem 8 -- $NICE /usr/bin/time -f "maturin %e s %M kB" maturin develop --release -q
.venv/bin/python -I -c "import sys, numpy, scipy, rang, rang._core; print(sys.version.split()[0], 'numpy', numpy.__version__, 'scipy', scipy.__version__, rang._core.__file__)"
rustc +1.93 --version
echo SETUP-DONE
