#!/bin/bash
# sb.sh <worktree> <fixture> <label> [reps]: savebench.py on the symlink tree of
# <fixture> (dev-smoke: one chunk; dev-cal: 8 chunks of 69,888 rows, as apply)
set -u
R=~/rang-data/outputs/20261210-flagversion-save; W=$1; FX=$2; L=$3; N=${4:-3}
CR=1048576; [ "$FX" = dev-cal ] && CR=69888
mkdir -p $R/sb
export RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8
echo "$L start $(date -u +%FT%TZ) load $(cut -d' ' -f1-3 /proc/loadavg) commit $(git -C $W rev-parse --short HEAD)" >> $R/sb/notes
cd $R && $W/.venv/bin/python $R/savebench.py $R/sl/$FX.ms $CR $N $R/sb/$L.json $L >> $R/sb/sb.log 2>&1
echo "$L rc $? end $(date -u +%FT%TZ) load $(cut -d' ' -f1-3 /proc/loadavg)" >> $R/sb/notes
