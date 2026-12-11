#!/bin/bash
# probe.sh <worktree> <fixture> <name> <probe|plain>: one apply on a fresh copy of
# prep-<fixture> (MS, flag versions, run directory), timed by /usr/bin/time -v; with
# `probe` its parts by probe.py. Then the SHA-256 of every file of the MS and its flag
# versions after the apply (dev_bench's hashing, hashes.json). The copy is left in
# probe/<name>; it is deleted afterwards by its exact path.
set -u
R=~/rang-data/outputs/20261210-apply-calwt-fast; W=$1; FX=$2; N=$3; MODE=$4
D=$R/probe/$N; mkdir -p $D
P=$R/prep-$FX
cp -a $P/$FX.ms $D/$FX.ms; cp -a $P/$FX.ms.flagversions $D/$FX.ms.flagversions
cp -a $P/run $D/run; chmod -R u+w $D/$FX.ms $D/$FX.ms.flagversions $D/run
python3 -c "import json,sys; p=sys.argv[1]; s=json.load(open(p)); s['ms']=sys.argv[2]; json.dump(s,open(p,'w'),indent=1)" $D/run/state.json $D/$FX.ms
CFG=${PROBE_CFG:-$(ls $P/*.yaml | head -1)}
export RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8 PROBE_OUT=$D/phases.json
echo "start $(date -u +%FT%TZ) load $(cut -d' ' -f1-3 /proc/loadavg) commit $(git -C $W rev-parse --short HEAD) mode $MODE" > $D/notes
if [ "$MODE" = probe ]; then CMD=($W/.venv/bin/python $R/probe.py); else CMD=($W/.venv/bin/rang-core); fi
s=$(date +%s.%N)
/usr/bin/time -v -o $D/apply.time "${CMD[@]}" apply $CFG $D/$FX.ms --run-dir $D/run > $D/apply.log 2>&1
echo "rc $? wall $(python3 -c "print(round($(date +%s.%N)-$s,1))") load $(cut -d' ' -f1-3 /proc/loadavg)" >> $D/notes
cp $D/run/apply/summary.json $D/summary.json 2>/dev/null
cd $W && .venv/bin/python - $D $FX <<'PY' >> $D/notes 2>&1
import json, sys
from pathlib import Path
sys.path.insert(0, "tools")
import dev_bench as db
d, fx = Path(sys.argv[1]), sys.argv[2]
ms = d / f"{fx}.ms"
h = {"ms": db.tree_hashes(ms, str(d)), "flagversions": db.flagversion_hashes(ms, str(d)),
     "apply_run": db.tree_hashes(d / "run" / "apply", str(d))}
(d / "hashes.json").write_text(json.dumps(h, indent=0, sort_keys=True))
print("hashed", len(h["ms"]), len(h["flagversions"]), len(h["apply_run"]))
PY
echo "done $(date -u +%FT%TZ)" >> $D/notes
