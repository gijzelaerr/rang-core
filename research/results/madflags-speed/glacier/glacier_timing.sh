#!/bin/bash
# 3 interleaved rounds, base (564d0cc0) then branch: the output-hash gate (--json) and the Sd round alone (sd.py), exclusive.
B=C:/Users/gijsm/Build/tmp/20261210-madflags-speed
W=C:/Users/gijsm/Worktrees/rang/madflags-speed
P=$W/.venv/Scripts/python.exe
cd $B
until [ "$(date +%H)" -ge 21 ]; do sleep 30; done
for r in 1 2 3; do
  for arm in base branch; do
    if [ $arm = base ]; then T=$B/base; PP=$B/base/python; else T=$W; PP=; fi
    PYTHONPATH=$PP python C:/Users/gijsm/Github/rang/tools/heavy_lock.py run -- $P $T/tools/output_hash_gate.py --json > $B/gate-$arm-$r.json 2> $B/gate-$arm-$r.err
    echo "gate $arm-$r rc=$?" >> $B/timing-progress.txt
    PYTHONPATH=$PP python C:/Users/gijsm/Github/rang/tools/heavy_lock.py run -- $P sd.py $T work sd-$arm-$r >> $B/sd-times.jsonl 2>> $B/sd.err
    echo "sd $arm-$r rc=$?" >> $B/timing-progress.txt
  done
done
echo TIMING-DONE >> $B/timing-progress.txt
