#!/bin/bash
# F8 section 8's host timing, nash side: 1,000 steps of the target trainers of arms A and B on the
# F4-era shards present on both hosts (glacier's copy, same bytes). Nothing is scored: the run stops
# at a checkpoint, before the validation loss.
source $(dirname $0)/common.sh
job time-A-target 12 72 $PY examples/f8_setpool_train.py $O/A-target/shards/target $O/time-train/A --seed 2 --steps 30000 --stop-at 1000 --device cpu
job time-B-target 12 72 $PY examples/f5_train.py $O/B-target/shards/target $O/time-train/B --seed 2 --steps 30000 --stop-at 1000 --device cpu --balance-real
