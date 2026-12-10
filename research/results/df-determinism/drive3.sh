#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# After drive2: arm e, calibrate serial (RANG_CAL_CONCURRENT=0) at 2.4 GiB, against c.
R=$HOME/rang-data/outputs/20261210-df-determinism
cd "$R"
while [ ! -e drive2.DONE ]; do sleep 60; done
./run.sh arm e 8 RANG_CAL_CONCURRENT=0 -- --expect "$R/bench/c/bench.json" --set data.memory_limit_gb=2.4
date -Is > drive3.DONE
