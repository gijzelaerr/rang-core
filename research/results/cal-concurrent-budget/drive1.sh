#!/bin/bash
# build the branch, then the dev_bench identity runs
R=$HOME/rang-data/outputs/20261210-cal-concurrent-budget
cd $R && ./phase.sh build && ./phase.sh bench
date -Is > $R/drive1.DONE
