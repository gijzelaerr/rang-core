#!/bin/bash
# probe.sh <name> <serial 0|1> [py-spy]: one apply of dev-smoke on a fresh copy of prep, phases timed
# The MS copy is left in probe/<name>; delete it by its exact path afterwards.
set -u
R=~/rang-data/outputs/20261210-apply-rust-chunk; M=~/Worktrees/rang/apply-rust-chunk-main
N=$1; S=$2; SPY=${3:-}
D=$R/probe/$N; mkdir -p $D
cp -a $R/prep/dev-smoke.ms $D/dev-smoke.ms; chmod -R u+w $D/dev-smoke.ms
cp -a $R/prep/run $D/run; chmod -R u+w $D/run
python3 -c "import json,sys; p=sys.argv[1]; s=json.load(open(p)); s['ms']=sys.argv[2]; json.dump(s,open(p,'w'),indent=1)" $D/run/state.json $D/dev-smoke.ms
CFG=$(ls $R/prep/*.yaml | head -1)
export RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8 PROBE_OUT=$D/phases.json PROBE_SERIAL=$S
CMD=($M/.venv/bin/python $R/probe.py apply $CFG $D/dev-smoke.ms --run-dir $D/run)
s=$(date +%s.%N)
if [ -n "$SPY" ]; then
  $M/.venv/bin/py-spy record ${SPYARGS:---threads --gil --rate 200} --format raw -o $D/${SPYOUT:-gil.txt} -- "${CMD[@]}" > $D/apply.log 2>&1
else
  /usr/bin/time -v -o $D/apply.time "${CMD[@]}" > $D/apply.log 2>&1
fi
echo "rc $? wall $(python3 -c "print(round($(date +%s.%N)-$s,1))") load $(cut -d" " -f1-3 /proc/loadavg)" > $D/notes
