#!/bin/bash
# SPDX-License-Identifier: MIT
# malloc-523 re-measure (2026-12-14) of dd225d4e (heap watchdog at 0.9 of
# data.memory_limit_gb) against main 42439a86: dev-cal calibrate at the
# default limit and at memory_limit_gb 3. Run root 20261214-malloc-523b.
set -euo pipefail
cd /home/gijs/rang-data/outputs/20261214-malloc-523b
S=./nash.sh
$S inputs
$S src main 42439a86
$S src branch dd225d4e
$S build main
$S overlay
$S bins
$S bench dev-cal main-1 branch-1 branch-2 main-2 main-3 branch-3
SUB=-lim3 SETS="data.memory_limit_gb=3" $S bench dev-cal main-1 branch-1 branch-2 main-2
echo "DRIVE DONE $(date -Is)"