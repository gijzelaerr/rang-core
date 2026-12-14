#!/bin/bash
# SPDX-License-Identifier: MIT
# setup.sh: nash, research/dev-img-eso.md amendment A1. Worktree of the branch,
# its venv (quick check builds the extension), a casacore venv for the fixture
# builder, the run root with arm B's configuration.
set -eu
source ~/.rang-env.sh
export UV_LINK_MODE=copy
R=~/rang-data/outputs/20261212-dev-img-eso
W=~/Worktrees/rang/dev-img-eso
OLD=~/rang-data/outputs/20261206-imager-next
mkdir -p $R/logs
cp -n $OLD/config-B.yaml $OLD/firstpass-avg8.yaml $R/
if [ ! -d $W ]; then
  git -C ~/Github/rang fetch -q origin dev-img-eso
  git -C ~/Github/rang worktree add --detach $W "$1"
fi
cd $W
git rev-parse HEAD > $R/logs/commit.txt
for m in Cargo.toml core/Cargo.toml core/py/Cargo.toml; do cargo fetch --manifest-path $m > /dev/null 2>&1 || true; done
SECONDS=0
python3 ~/Github/rang/tools/heavy_lock.py run --slots 8 --mem 8 -- nice -n 19 ionice -c3 python3 tools/check_all.py --quick
echo "quick check wall $SECONDS s (lock wait included)"
.venv/bin/rang-core --version
uv pip install -q --python .venv/bin/python scipy
[ -d .venv-fx ] || uv venv -q --python 3.12 .venv-fx
uv pip install -q --python .venv-fx/bin/python python-casacore numpy
.venv-fx/bin/python -c "import casacore, numpy; print('casacore', casacore.__version__)"
.venv/bin/python -c "import scipy, astropy, rang; print('scipy', scipy.__version__, 'astropy', astropy.__version__)"
