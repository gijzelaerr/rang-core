#!/bin/bash
# SPDX-License-Identifier: MIT
# malloc-523: the runs, one after the other, each its own heavy-lock hold.
# Arms interleaved: main, env (main with glibc's malloc variables in the
# environment of every stage) and branch (main's build with the branch's
# Python: the settings in calibrate only).
cd /home/gijs/rang-data/outputs/20261214-malloc-523 || exit 1
./nash.sh bench dev-smoke main-1 env-1 branch-1 branch-2 env-2 main-2 main-3 branch-3 env-3
./nash.sh bench dev-cal main-1 branch-1 env-1 env-2 branch-2 main-2 main-3 branch-3
# memory: a limit that sizes the chunks (3 GiB), calibrate alone
SUB=-lim3 SETS="data.memory_limit_gb=3" ./nash.sh bench dev-cal main-1 branch-1
# `rang-core run`: the five stages in one process
SUB=-run STAGES=run SETS="run.stages=[flag,calibrate,apply,image,selfcal]" ./nash.sh bench dev-smoke main-1 branch-1
echo "DRIVE DONE $(date -Is)"
