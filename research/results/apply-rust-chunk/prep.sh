#!/bin/bash
# prep.sh: dev-smoke flag + calibrate on main, MS kept, for the apply probes
set -u
R=~/rang-data/outputs/20261210-apply-rust-chunk; M=~/Worktrees/rang/apply-rust-chunk-main
cd $M && $M/.venv/bin/python tools/dev_bench.py dev-smoke --rang-core $M/.venv/bin/rang-core \
  --threads 8 --out $R/prep --stages flag calibrate --keep > $R/prep.log 2>&1
echo "rc $?" >> $R/prep.log
