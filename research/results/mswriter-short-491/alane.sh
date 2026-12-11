#!/bin/bash
# alane.sh: after drive.sh, prep dev-smoke (flag calibrate, main, kept), then apply alone
# M B M B M B M B, then one cProfile'd apply per arm.
set -u
R=/home/gijs/rang-data/outputs/20261211-mswriter-short-491
M=/home/gijs/Worktrees/rang/mswriter-short-491-main; B=/home/gijs/Worktrees/rang/mswriter-short-491
L="python3 /home/gijs/Github/rang/tools/heavy_lock.py run --slots 8 --mem 24 -- nice -n 19 ionice -c3"
while [ ! -e $R/drive.DONE ]; do sleep 30; done
(cd $M && $L $M/.venv/bin/python tools/dev_bench.py dev-smoke --rang-core $M/.venv/bin/rang-core \
  --threads 8 --out $R/prep-dev-smoke --keep --stages flag calibrate > $R/prep-dev-smoke.log 2>&1)
echo "prep rc $?" >> $R/alane.log
for i in 1 2 3 4; do
  $L bash $R/aprobe.sh $M m$i; tail -1 $R/aprobe/m$i/notes >> $R/alane.log; grep "^rc" $R/aprobe/m$i/notes >> $R/alane.log
  $L bash $R/aprobe.sh $B b$i; grep "^rc" $R/aprobe/b$i/notes >> $R/alane.log
done
PROFILE=1 $L bash $R/aprobe.sh $M mp; PROFILE=1 $L bash $R/aprobe.sh $B bp
echo ALANE_DONE >> $R/alane.log; echo DONE > $R/alane.DONE
