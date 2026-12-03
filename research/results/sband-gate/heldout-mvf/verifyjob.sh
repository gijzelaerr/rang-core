#!/bin/bash
set -u
export PATH=/usr/bin:$PATH
cd /d/rang/data/sband-heldout-mvf
V=/d/rang/tmp/20261203-sband-fetch-venv/Scripts/python.exe
R=C:/Users/gijsm/Worktrees/rang/sband-heldout-fetch/research/results/sband-gate/scripts/sg_refetch.py
for b in 1680455600 1747682474; do t=$(date +%s); $V $R verify . $b > logs/verify-$b.log 2>&1; echo "$(date -u +%FT%TZ) verify $b rc $? $(( $(date +%s)-t )) s" | tee -a logs/steps.log; done
