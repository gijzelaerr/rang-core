#!/bin/bash
# aprobe.sh <worktree> <name>: one `rang-core apply` on a fresh copy of prep-dev-smoke
# (MS, flag versions, run directory; dev_bench --stages flag calibrate --keep, main),
# timed by /usr/bin/time -v, then dev_bench's hashes of the MS, its flag versions and
# the apply run directory (hashes.json). After apply-calwt-fast's probe.sh.
set -u
R=/home/gijs/rang-data/outputs/20261211-mswriter-short-491; W=$1; N=$2; FX=dev-smoke
D=$R/aprobe/$N; mkdir -p $D
P=$R/prep-$FX
cp -a $P/$FX.ms $D/$FX.ms; cp -a $P/$FX.ms.flagversions $D/$FX.ms.flagversions
cp -a $P/run $D/run; chmod -R u+w $D/$FX.ms $D/$FX.ms.flagversions $D/run
python3 -c "import json,sys; p=sys.argv[1]; s=json.load(open(p)); s['ms']=sys.argv[2]; json.dump(s,open(p,'w'),indent=1)" $D/run/state.json $D/$FX.ms
CFG=$(ls $P/*.yaml | head -1)
export RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8
echo "start $(date -u +%FT%TZ) load $(cut -d' ' -f1-3 /proc/loadavg) commit $(git -C $W rev-parse --short HEAD)" > $D/notes
s=$(date +%s.%N)
CMD=($W/.venv/bin/rang-core); [ -n "${PROFILE:-}" ] && CMD=($W/.venv/bin/python -m cProfile -o $D/apply.prof $W/.venv/bin/rang-core)
/usr/bin/time -v -o $D/apply.time "${CMD[@]}" apply $CFG $D/$FX.ms --run-dir $D/run > $D/apply.log 2>&1
echo "rc $? wall $(python3 -c "print(round($(date +%s.%N)-$s,1))") load $(cut -d' ' -f1-3 /proc/loadavg)" >> $D/notes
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
