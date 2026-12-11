#!/bin/bash
# lane A: branch build and probe, then dev-cal as configured, interleaved after main-1
cd $HOME/rang-data/outputs/20261210-crosshand-par
bash run.sh build branch origin/crosshand-par > drive2.log 2>&1 || { touch DRIVE2.FAIL; exit 1; }
bash run.sh probe branch >> drive2.log 2>&1
until [ -e DRIVE1.DONE ]; do sleep 30; done
E=(--expect bench/main-1/bench.json)
bash run.sh arm branch br-1 "${E[@]}" >> drive2.log 2>&1
bash run.sh arm main main-2 "${E[@]}" >> drive2.log 2>&1
bash run.sh arm branch br-2 "${E[@]}" >> drive2.log 2>&1
bash run.sh arm main main-3 "${E[@]}" >> drive2.log 2>&1
bash run.sh arm branch br-3 "${E[@]}" >> drive2.log 2>&1
touch DRIVE2.DONE
