#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# fast-subminor-depth (copy of speed-main-vs-070's): wall-time watchdog for one run (the suspected PR 650 table-write hang).
# Usage: watchdog.sh RUN_DIR AFTER_S    (started beside `speed.py run`, exits when the run ends)
# After AFTER_S seconds from its start it samples, once a minute, the CPU of every process whose
# command line names RUN_DIR/selfcal. If they used under 6 CPU-s in 60 s (0.1 core) the run counts
# as hung: the threads' states and wait channels are written to RUN_DIR/hang.txt (py-spy cannot
# attach on nash, ptrace_scope 1), and the processes are stopped with TERM, then KILL.
set -u
d=$1; after=$2; t0=$(date +%s); tick=$(getconf CLK_TCK)
pids() { pgrep -f -- "--run-dir $d/selfcal" || true; }
cpu() { local s=0 p; for p in $(pids); do
  for t in /proc/"$p"/task/*/stat; do s=$((s + $(awk '{print $14 + $15}' "$t" 2>/dev/null || echo 0))); done
done; echo $s; }
while :; do
  sleep 60
  [ -f "$d/result.json" ] && exit 0
  [ $(( $(date +%s) - t0 )) -gt 6000 ] && exit 0  # the run's own timeout is 5400 s
  if [ -z "$(pids)" ]; then [ -n "${seen:-}" ] && exit 0; continue; fi
  seen=1
  [ $(( $(date +%s) - t0 )) -lt "$after" ] && continue
  a=$(cpu); sleep 60; b=$(cpu)
  if [ $(( (b - a) / tick )) -lt 6 ]; then
    { date -Is; echo "hung: $(( (b - a) / tick )) CPU-s in 60 s after $(( $(date +%s) - t0 )) s"
      for p in $(pids); do echo "== pid $p: $(tr '\0' ' ' < /proc/"$p"/cmdline)"
        for t in /proc/"$p"/task/*; do echo "${t##*/} $(awk '{print $3}' "$t/stat") $(cat "$t/wchan" 2>/dev/null) $(cat "$t/comm")"; done
      done
      tail -20 "$d/out/selfcal.log"; } > "$d/hang.txt" 2>&1
    for p in $(pids); do kill -TERM "$p"; done; sleep 30
    for p in $(pids); do kill -KILL "$p"; done
    exit 9
  fi
done
