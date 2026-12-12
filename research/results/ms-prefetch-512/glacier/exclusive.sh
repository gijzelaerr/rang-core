#!/bin/sh
# Issue #512: the exclusive timing on glacier, inside one exclusive hold
# (heavy_lock.py run -- python guard.py ROOT sh exclusive.sh ROOT).
# A two-repetition distance check at -j 8, then 3 interleaved main/branch
# pairs per mode at -j 8 and at -j 4.
set -e
ROOT="$1"
HERE="$(dirname "$0")"
python "$HERE/sweep.py" "$ROOT" 2 8 exclusive-sweep-j8 t1 main,d32,d64,d128
python "$HERE/run.py" "$ROOT" 3 8 exclusive-j8
python "$HERE/run.py" "$ROOT" 3 4 exclusive-j4
