#!/bin/bash
# stress30.sh <tag>: the #438 receipt-walk stress test 30 times in the flaky-tests worktree
cd /c/Users/gijsm/Worktrees/rang/flaky-tests
p=0; f=0
for i in $(seq 1 30); do
  if .venv/Scripts/python.exe -m pytest -q -p no:cacheprovider tests/test_core_cli.py::test_receipt_walk_survives_a_job_file_being_replaced > /dev/null 2>&1; then p=$((p+1)); else f=$((f+1)); fi
done
echo "$1: $p passed, $f failed of 30"
