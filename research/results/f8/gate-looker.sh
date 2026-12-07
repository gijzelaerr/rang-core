#!/bin/bash
# F8 agent 2026-12-06: keeps gpu_gate.py's P10-absence count continuous while a driver waits in glacier's lock
# (the count resets after a 300 s gap between looks, so a lock wait over 5 min ended in rc 75). Only looks;
# writes nothing but gpu_gate's own p10-absent.json. Ends when both drivers are gone.
while pgrep -f run-driver.sh > /dev/null 2>&1 || ps -ef | grep -q "[r]un-driver.sh"; do
  python C:/Users/gijsm/Worktrees/rang/f8-flagger/research/results/f8/gpu_gate.py check > /dev/null 2>&1; sleep 120; done
echo "$(date +%FT%T) gate-looker ended" >> /d/rang/outputs/20261128-f8/drivers.log
