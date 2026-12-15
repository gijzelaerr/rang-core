#!/bin/bash
# SPDX-License-Identifier: MIT
# usage: bench479.sh VARIANT REP
v=$1; r=$2; w=/home/user/bench479/$v-$r; rm -rf $w; mkdir -p $w
cp -r /home/user/cut479/a1-full.ms $w/a1-small.ms; cp /home/user/ex479/config.yaml /home/user/ex479/strategy.yaml $w/
cd $w && PYTHONPATH=/home/user/pyb/$v /home/user/venv/bin/python -m rang.core_cli --no-receipt run config.yaml a1-small.ms > run.log 2>&1
grep "done in" run.log | tr "\n" " "; echo
python3 - "$w" <<'PY'
import json,sys,glob
from pathlib import Path
w=Path(sys.argv[1]); out={}
for f in sorted(glob.glob(str(w/"a1-small.ms.rang-run"/"*"/"state.json"))):
    s=json.load(open(f)); out[Path(f).parent.name]=round(s.get("seconds") or s.get("wall_seconds") or -1,2)
print(out)
PY
