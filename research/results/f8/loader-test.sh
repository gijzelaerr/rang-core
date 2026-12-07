#!/bin/bash
# F8 loader change: old tree (cfb0237d) against new (TREE), arrays and one shard by sha256, peak RSS.
# Run under the host's lock by the caller. Usage: loader-test.sh NEWTREE OLDTREE OUT
set -e
N=$1; OLD=$2; T=$3; PY=$HOME/Worktrees/rang/f8-flagger/.venv/bin/python; mkdir -p $T
run(){ /usr/bin/time -f "$2 wall %e s rss %M KB" $PY -u $N/research/results/f8/loader_test.py "$1" $T/$2.json "${@:3}"; }
# cut scan (244,776 rows, more than 32 dumps) with a shard; short scan (32 dumps or fewer), no cut
run $OLD long-old 1749428161 12 target --shard $T/shard-old
run $N long-new 1749428161 12 target --new --shard $T/shard-new
S=$($PY - <<'P'
import json, pathlib
C = pathlib.Path.home() / "rang-data/outputs/dl2-data-20261119"
m = json.loads((C / "manifests/stage1.json").read_text())["entries"]
c = [e for e in m if e["cbid"] == "1629213076" and e["class"] == "calibrator"]
print(min(c, key=lambda e: e["rows"])["scan"])
P
)
run $OLD short-old 1629213076 $S calibrator
run $N short-new 1629213076 $S calibrator --new
# the longest scan: the old read needs about 165 GB, so new against a plain row-range read
run $N longest-new 1611426666 20 target --new --contiguous
run $N longest-peak 1611426666 20 target --new --shard $T/shard-longest
$PY - $T <<'P'
import json, sys
T = sys.argv[1]
r = {k: json.load(open(f"{T}/{k}.json")) for k in
     ("long-old", "long-new", "short-old", "short-new", "longest-new")}
ok = (r["long-old"]["hashes"] == r["long-new"]["hashes"]
      and r["short-old"]["hashes"] == r["short-new"]["hashes"]
      and r["long-old"]["shard"] == r["long-new"]["shard"]
      and r["long-old"]["record"] == r["long-new"]["record"]
      and all(r["longest-new"]["contiguous_equal"].values()))
print("LOADER TEST", "EQUAL" if ok else "DIFFERS")
sys.exit(not ok)
P
