#!/bin/bash
# probe2.sh <worktree> <fixture> <name>: probe.sh without its sync before the apply, so
# the copy's dirty pages are still being written back (as after calibrate in a run); one apply on a fresh copy of prep-<fixture>
# (MS, its flag versions and the run directory), the parts timed by probe.py.
# The copy is left in probe2/<name>; deleted by its exact path afterwards.
set -u
R=~/rang-data/outputs/20261210-flagversion-save; W=$1; FX=$2; N=$3
D=$R/probe2/$N; mkdir -p $D
P=$R/prep-$FX
cp -a $P/$FX.ms $D/$FX.ms; cp -a $P/$FX.ms.flagversions $D/$FX.ms.flagversions
cp -a $P/run $D/run; chmod -R u+w $D/$FX.ms $D/$FX.ms.flagversions $D/run
python3 -c "import json,sys; p=sys.argv[1]; s=json.load(open(p)); s['ms']=sys.argv[2]; json.dump(s,open(p,'w'),indent=1)" $D/run/state.json $D/$FX.ms
CFG=$(ls $P/*.yaml | head -1)
export RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8 PROBE_OUT=$D/phases.json
echo "start $(date -u +%FT%TZ) load $(cut -d' ' -f1-3 /proc/loadavg) commit $(git -C $W rev-parse --short HEAD)" > $D/notes
s=$(date +%s.%N)
/usr/bin/time -v -o $D/apply.time $W/.venv/bin/python $R/probe.py apply $CFG $D/$FX.ms --run-dir $D/run > $D/apply.log 2>&1
echo "rc $? wall $(python3 -c "print(round($(date +%s.%N)-$s,1))") load $(cut -d' ' -f1-3 /proc/loadavg)" >> $D/notes
