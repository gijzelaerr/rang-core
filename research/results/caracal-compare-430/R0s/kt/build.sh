#!/bin/bash
# caracal-compare-430 amendment 12: CARACal + PR #1717 venv and a TBB cubical image, in the
# run root's caracal-1717/ (CARACAL for k.sh; CARACAL_IMAGES = caracal-1717/images).
#   nice -n 19 ionice -c3 bash build.sh > build.log 2>&1   (inside a shared heavy_lock hold)
set -euo pipefail
T=/home/gijs/rang-data/outputs/20261219-tier1-K-threaded
C=$T/caracal-1717
OLD=/home/gijs/rang-data/oracles/caracal-1.2.2
PR=c2e268b323e0ede545d94cd2d7b5ff36e1b777fd
mkdir -p "$C/images"
# 1. venv: CARACal 1.2.2's frozen dependencies as constraints, then caracal at the PR head
git -C /home/gijs/Github/caracal cat-file -e "$PR^{commit}"
rm -rf -- "/home/gijs/rang-data/outputs/20261219-tier1-K-threaded/caracal-1717/src"
git -C /home/gijs/Github/caracal worktree prune; git -C /home/gijs/Github/caracal worktree add --detach "$C/src" "$PR"
grep -v '^caracal @' "$OLD/venv.freeze.txt" > "$C/constraints.txt"
[ -x "$C/venv/bin/python" ] || uv venv --python /usr/bin/python3.12 "$C/venv"
uv pip install --python "$C/venv/bin/python" --index-url https://pypi.org/simple -r "$C/constraints.txt"
uv pip install --python "$C/venv/bin/python" --index-url https://pypi.org/simple --no-deps "$C/src"
uv pip freeze --python "$C/venv/bin/python" > "$C/venv.freeze.txt"
diff <(grep -v '^caracal' "$OLD/venv.freeze.txt") <(grep -v '^caracal' "$C/venv.freeze.txt") && echo "freeze: equal to 1.2.2's apart from caracal"
"$C/venv/bin/python" -c "import caracal; print('caracal', caracal.__version__, caracal.__file__)"
grep -n 'dist-nthread' "$C/venv/lib/python3.12/site-packages/caracal/workers/selfcal_worker.py"
# 2. images: the 1.2.2 set, cubical rebuilt with tbb==2021.6.0 (Stimela-classic#819's pin)
for f in "$OLD"/images/*.sif; do
  b=$(basename "$f"); [ "$b" = stimela_cubical_1.7.8-dev.sif ] || ln -sfn "$f" "$C/images/$b"
done
S=$T/sbx
apptainer build --fakeroot --sandbox "$S" "$OLD/images/stimela_cubical_1.7.8-dev.sif"
apptainer exec --fakeroot --writable "$S" /opt/venv/bin/pip install --no-cache-dir --index-url https://pypi.org/simple tbb==2021.6.0
apptainer build --force --fakeroot "$C/images/stimela_cubical_1.7.8-dev.sif" "$S"
# the sandbox is owned by fakeroot subuids: remove it from inside a fakeroot container
apptainer exec --fakeroot --bind "$T:/w" "$OLD/images/stimela_cubical_1.7.8-dev.sif" rm -rf -- "/w/sbx"
sha256sum "$OLD/images/stimela_cubical_1.7.8-dev.sif" "$C/images/stimela_cubical_1.7.8-dev.sif"
# 3. numba's threading layer inside the image
apptainer exec "$C/images/stimela_cubical_1.7.8-dev.sif" /opt/venv/bin/python -c "
import numba, numpy as np
from numba import njit, prange, config, threading_layer
config.THREADING_LAYER = 'safe'
@njit(parallel=True)
def f(a):
    s = 0.0
    for i in prange(a.size): s += a[i]
    return s
f(np.ones(1000)); print('numba', numba.__version__, 'threading layer', threading_layer())"
apptainer exec "$C/images/stimela_cubical_1.7.8-dev.sif" /opt/venv/bin/python -m numba -s | grep -i 'tbb'
echo BUILD-OK
