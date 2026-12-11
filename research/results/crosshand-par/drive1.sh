#!/bin/bash
cd $HOME/rang-data/outputs/20261210-crosshand-par
bash run.sh build main 564b4ba8 > drive1.log 2>&1 || { touch DRIVE1.FAIL; exit 1; }
bash run.sh probe main >> drive1.log 2>&1
bash run.sh arm main main-1 >> drive1.log 2>&1
touch DRIVE1.DONE
