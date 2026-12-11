#!/bin/bash
# lane B: dev-cal with calibrate.average_time false (the package default)
cd $HOME/rang-data/outputs/20261210-crosshand-par
U=(--set calibrate.average_time=false)
bash run.sh arm main um-1 "${U[@]}" > drive3.log 2>&1
until [ -e build-branch.DONE ] || [ -e DRIVE2.FAIL ]; do sleep 30; done
[ -e DRIVE2.FAIL ] && exit 1
X=(--expect bench/um-1/bench.json)
bash run.sh arm branch ub-1 "${U[@]}" "${X[@]}" >> drive3.log 2>&1
bash run.sh arm main um-2 "${U[@]}" "${X[@]}" >> drive3.log 2>&1
bash run.sh arm branch ub-2 "${U[@]}" "${X[@]}" >> drive3.log 2>&1
bash run.sh arm main um-3 "${U[@]}" "${X[@]}" >> drive3.log 2>&1
bash run.sh arm branch ub-3 "${U[@]}" "${X[@]}" >> drive3.log 2>&1
touch DRIVE3.DONE
