#!/bin/bash
# SPDX-License-Identifier: MIT
# main's tools/dev_bench.py (git show 1f40b588:tools/dev_bench.py) on dev-smoke, same extension, threads and
# paths as drive.sh's run: the branch's change must leave 0 differences
set -u
W=C:/Users/gijsm/Worktrees/rang/dev-smoke-sky; S=D:/rang/tmp/20261203-dev-smoke-sky
git -C $W show 1f40b588:tools/dev_bench.py > $S/dev_bench_main.py
cd $W
$W/.venv/Scripts/python.exe $S/dev_bench_main.py dev-smoke --fixtures $S/fixtures --d-cfg $S/Dcfg \
  --rang-core $W/.venv/Scripts/rang-core.exe --threads 6 --out $S/smoke-main --expect $S/smoke/bench.json
echo "main rc $? $(date -Is)"
