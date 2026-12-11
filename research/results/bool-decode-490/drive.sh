#!/bin/bash
# drive.sh (nash): 3 rounds of main, fill: flag_micro.py and savebench.py on the
# dev-cal symlink tree, each job its own shared heavy-lock hold, nice 19 / ionice -c3.
set -u
R=~/rang-data/outputs/20261211-bool-decode-490
SB=$R/src-main/research/results/flagversion-save/savebench.py
cp -n $SB $R/savebench.py
export RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8
L="python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 8 --mem 24 --"
mkdir -p $R/runs
for r in 1 2 3; do
  for a in main fill; do
    echo "r$r $a micro start $(date -u +%FT%TZ) load $(cut -d' ' -f1-3 /proc/loadavg)" >> $R/runs/notes
    $L nice -n 19 ionice -c3 $R/$a-venv/bin/python $R/flag_micro.py $R/sl/dev-cal.ms $R/runs/micro-$a-r$r.json 3 >> $R/runs/micro.log 2>&1
    echo "r$r $a micro rc $? end $(date -u +%FT%TZ)" >> $R/runs/notes
    cd $R && $L nice -n 19 ionice -c3 $R/$a-venv/bin/python $R/savebench.py $R/sl/dev-cal.ms 69888 3 $R/runs/sb-$a-r$r.json $a-r$r >> $R/runs/sb.log 2>&1
    echo "r$r $a save rc $? end $(date -u +%FT%TZ) load $(cut -d' ' -f1-3 /proc/loadavg)" >> $R/runs/notes
  done
done
echo DRIVE_DONE >> $R/runs/notes
