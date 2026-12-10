#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #82: 3 interleaved timed runs per arm (base: main fc26816a, branch), each its own
# heavy-lock hold (shared 10 slots: parent and child together reach about 9
# cores). Writes TIMING.DONE at the end.
set -uo pipefail
R=$HOME/rang-data/outputs/20261210-cal-concurrent
cfg=$1
L=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 10 --mem 16 -- nice -n 19 ionice -c3)
for r in r1 r2 r3; do
  for arm in base branch; do "${L[@]}" "$R/time.sh" "$arm" "$r" "$cfg"; done
done
date -Is > "$R/TIMING.DONE"
