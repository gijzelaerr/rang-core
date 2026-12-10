#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Build main, then arms a-d (each compared with a). Arm e is started by hand
# once c and d are read.
set -uo pipefail
R=$HOME/rang-data/outputs/20261210-df-determinism
cd "$R"
A=$R/bench/a/bench.json
./run.sh build "$1" || exit 1
./run.sh arm a 8
./run.sh arm b 8 -- --expect "$A"
./run.sh arm c 8 -- --expect "$A" --set data.memory_limit_gb=2.4
./run.sh arm d 2 -- --expect "$A"
date -Is > drive.DONE
