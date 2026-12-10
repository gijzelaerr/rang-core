#!/bin/bash
# lane-probe-base.sh <fixture> <n>: n apply probes on the base build
set -u
R=~/rang-data/outputs/20261210-apply-setup; B=~/Worktrees/rang/apply-setup-base
L="python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 8 --mem 16 -- nice -n 19 ionice -c3"
for i in $(seq 1 $2); do $L bash $R/probe.sh $B $1 base-$1-$i; done
echo DONE > $R/lane-probe-base-$1.DONE
