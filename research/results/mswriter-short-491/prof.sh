#!/bin/bash
# prof.sh <venv-python> <label>: micro2 on the synthetic MS and on dev-smoke
set -u
R=~/rang-data/outputs/20261211-mswriter-short-491
PY=$1; L=$2
cd $R
if [ ! -d $R/synth/micro.ms ]; then
  mkdir -p $R/synth
  $PY -c "
import importlib.util, sys
spec = importlib.util.spec_from_file_location('w1', '$HOME/Worktrees/rang/mswriter-short-491-main/examples/w1_writeback.py')
w1 = importlib.util.module_from_spec(spec); spec.loader.exec_module(w1)
w1.make_ms('$R/synth/micro.ms', 20000, 64, ncorr=4, flag='tiled', nant=16)
"
fi
mkdir -p $R/work
echo "start $(date -u +%FT%TZ) load $(cut -d' ' -f1-3 /proc/loadavg)" >> $R/prof-$L.log
$PY $R/micro2.py $R/synth/micro.ms $R/work synth-$L 300 >> $R/prof-$L.jsonl
$PY $R/micro2.py ~/rang-data/dev-fixtures/dev-smoke/dev-smoke.ms $R/work smoke-$L 300 >> $R/prof-$L.jsonl
echo "end $(date -u +%FT%TZ) load $(cut -d' ' -f1-3 /proc/loadavg)" >> $R/prof-$L.log
