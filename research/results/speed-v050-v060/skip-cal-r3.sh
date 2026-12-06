#!/usr/bin/env bash
# dev-cal repeats agree to 1 %: stop the dev-cal hold when its third pair starts
O=$HOME/Build/tmp/20261206-bench-v050/all.out
until grep -q "dev-cal v050-r3" $O; do sleep 5; done
p=$(pgrep -f "fixture.sh dev-cal")
pkill -TERM -f "dev_bench.py dev-cal"; kill $p
sleep 20; rm -rf $HOME/rang-data/outputs/20261206-bench-v050/dev-cal/v050-r3
echo "skipped dev-cal r3 pair at $(date +%H:%M:%S)" >> $O
