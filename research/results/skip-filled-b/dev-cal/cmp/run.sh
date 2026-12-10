#!/bin/bash
set -uo pipefail
R=$HOME/rang-data/outputs/20261210-skip-filled-b
S=$R/src-branch/research/results
PY=$R/venv-branch/bin/python
B=$R/bench
cd $R/cmp
run() { out=$1; shift; /usr/bin/time -v -o time-$out.txt "$@" > $out.json 2> $out.err; echo "$out rc $?"; }
run compare_92-off-1_on-xd-1 $PY $S/df-core/compare_92.py $B/off-1 $B/on-xd-1
run compare_92-main-1_on-xd-1 $PY $S/df-core/compare_92.py $B/main-1 $B/on-xd-1
run compare_92-off-1_on-kxd-1 $PY $S/df-core/compare_92.py $B/off-1 $B/on-kxd-1
run compare_92-main-1_off-1 $PY $S/df-core/compare_92.py $B/main-1 $B/off-1
run kx-off-1_on-kxd-1 $PY $S/skip-filled-b/kx.py $B/off-1 $B/on-kxd-1
run kx-on-xd-1_on-kxd-1 $PY $S/skip-filled-b/kx.py $B/on-xd-1 $B/on-kxd-1
run kx-off-1_on-xd-1 $PY $S/skip-filled-b/kx.py $B/off-1 $B/on-xd-1
touch CMP.DONE
