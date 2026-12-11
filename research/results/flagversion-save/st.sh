#!/bin/bash
# st.sh <worktree> <fixture> <label> [load]: one save under strace (fsync, fdatasync,
# rename, sync_file_range), quiet or beside a 16 GB dd into the run root
set -u
R=~/rang-data/outputs/20261210-flagversion-save; W=$1; FX=$2; L=$3; LOAD=${4:-}
CR=1048576; [ "$FX" = dev-cal ] && CR=69888
mkdir -p $R/st
export RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8
if [ -n "$LOAD" ]; then
  dd if=/dev/zero of=$R/load.bin bs=16M count=1000 2> $R/st/$L.dd &
  sleep 20
fi
grep -E "^(Dirty|Writeback):" /proc/meminfo | tr -s ' ' > $R/st/$L.mem
cd $R && strace -f -T -tt -e trace=fsync,fdatasync,rename,renameat,renameat2,sync_file_range \
  -o $R/st/$L.strace $W/.venv/bin/python $R/savebench.py $R/sl/$FX.ms $CR 1 $R/st/$L.json $L >> $R/st/st.log 2>&1
echo "$L rc $?" >> $R/st/st.log
grep -E "^(Dirty|Writeback):" /proc/meminfo | tr -s ' ' >> $R/st/$L.mem
if [ -n "$LOAD" ]; then wait; rm -f "/home/gijs/rang-data/outputs/20261210-flagversion-save/load.bin"; fi
