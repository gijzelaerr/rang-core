#!/bin/bash
# asec-521: micro521.py at 8, 4 and 1 core threads (shared lock, nice 19).
R=$HOME/rang-data/outputs/20261214-asec-521
for n in 8 4 1; do
  python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 10 --mem 24 -- nice -n 19 ionice -c3 \
    env RAYON_NUM_THREADS=$n OMP_NUM_THREADS=$n $R/venv-main/bin/python $R/micro521.py \
    $R/in/dev-cal/dev-cal.ms $R/in/cfg/firstpass_UHF.yaml 4 2
done
echo MICRO DONE
