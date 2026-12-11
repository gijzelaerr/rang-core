set -u
R=$HOME/rang-data/outputs/20261211-reorder-one-pass-3
S=$R/nash-merge-3.sh
cp -a $HOME/rang-data/outputs/20261210-reorder-one-pass-2/dev-smoke.ms $R/dev-smoke.ms
bash $S src main b9daa170ee9403be9bf2aa75e0e4c7708b6bb762
bash $S src merge d7ffd20f073a698374496f7643d23a37cbcb4ff7 $R/merge.bundle
bash $S build main > $R/build-main.log 2>&1; tail -1 $R/build-main.log
bash $S build merge > $R/build-merge.log 2>&1; tail -1 $R/build-merge.log
bash $S img iquv-main-1 iquv-merge-1 i-main-1 i-merge-1 mf-main-1 mf-merge-1 iquv-main-2 iquv-merge-2 i-main-2 i-merge-2 mf-main-2 mf-merge-2
bash $S memtest merge
bash $S memtest main
echo DONE > $R/driver.done
