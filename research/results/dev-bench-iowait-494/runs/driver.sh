#!/bin/bash
# driver.sh: issue #494 arms on dev-smoke, one at a time (under one lock booking).
# m0: origin/main's dev_bench.py (reference hashes); n1-3: the branch's, default;
# s1-3: the branch's with --sync, interleaved n, s; pn / ps: flag, calibrate,
# apply with a 6 GB buffered writer (best-effort class, like another user's job)
# started when apply begins.
set -u
R=~/rang-data/outputs/20261211-dev-bench-iowait-494
W=~/Worktrees/rang/dev-bench-iowait-494
PY=$W/.venv/bin/python
RC=$W/.venv/bin/rang-core
log() { echo "$(date -u +%FT%TZ) load $(cut -d' ' -f1-3 /proc/loadavg) $*" >> $R/driver.log; }
arm() { # arm <name> <tool> [args...]
  local n=$1 t=$2
  shift 2
  log "start $n"
  local s=$(date +%s)
  (cd $W && $PY $t dev-smoke --rang-core $RC --threads 8 --out $R/$n "$@") > $R/$n.out 2>&1
  log "end $n rc $? $(( $(date +%s) - s )) s"
}
noise() { # noise <arm>: wait for its apply.log, then write 6 GB and remove it
  local f=$R/$1/apply.log
  for i in $(seq 1 3600); do [ -e "$f" ] && break; sleep 0.2; done
  log "noise start $1"
  ionice -c2 -n4 dd if=/dev/zero of="$R/noise.bin" bs=1M count=6000 conv=fsync 2>> $R/noise.log
  rm -f "$R/noise.bin"
  log "noise end $1"
}
log "check: cgroup $(cat /proc/self/cgroup) ionice $(ionice -p $$)"
$PY - >> $R/driver.log 2>&1 <<PYEOF
import importlib.util, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("db", "$W/tools/dev_bench.py")
db = importlib.util.module_from_spec(spec); spec.loader.exec_module(db)
r = Path("$R/probe"); r.mkdir()
rec = db.run_stage("sh", "-c", "dd if=/dev/zero of=$R/probe/x bs=1M count=500 conv=fsync 2>/dev/null; sleep 1 #", "c", "m", r / "run", r / "p.log", None)
print("probe", rec)
(r / "x").unlink()
PYEOF
arm m0 $R/dev_bench_main.py
for i in 1 2 3; do
  arm n$i tools/dev_bench.py --expect $R/m0/bench.json
  arm s$i tools/dev_bench.py --sync --expect $R/m0/bench.json
done
noise pn & arm pn tools/dev_bench.py --stages flag calibrate apply --expect $R/m0/bench.json; wait
noise ps & arm ps tools/dev_bench.py --sync --stages flag calibrate apply --expect $R/m0/bench.json; wait
log "driver end"
