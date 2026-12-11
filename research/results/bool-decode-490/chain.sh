#!/bin/bash
R=/home/gijs/rang-data/outputs/20261211-bool-decode-490
L="python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 8 --mem 16 --"
$L nice -n 19 ionice -c3 bash $R/build.sh main > $R/build-main.log 2>&1; echo "build main rc $?" >> $R/chain.log
$L nice -n 19 ionice -c3 bash $R/build.sh fill > $R/build-fill.log 2>&1; echo "build fill rc $?" >> $R/chain.log
bash $R/drive.sh; echo CHAIN_DONE >> $R/chain.log
