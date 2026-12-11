set -u
S=$HOME/rang-data/outputs/20261210-reorder-one-pass-2/nash-merge.sh
R=$HOME/rang-data/outputs/20261210-reorder-one-pass-2
bash $S src main c872c33edbaa49d778e0feee6eee3b0379ef5fcd
bash $S src merge b8d03d1968f92bac9f2b4c58240ed18b041f8997 $R/merge.bundle
bash $S build main > $R/build-main.log 2>&1; tail -1 $R/build-main.log
bash $S build merge > $R/build-merge.log 2>&1; tail -1 $R/build-merge.log
while [ ! -e $R/cp.done ]; do sleep 10; done
bash $S img iquv-main-1 iquv-merge-1 i-main-1 i-merge-1 mf-main-1 mf-merge-1 iquv-main-2 iquv-merge-2 i-main-2 i-merge-2 mf-main-2 mf-merge-2
bash $S memtest merge
bash $S memtest main
bash $S unit merge
echo DONE > $R/driver.done
