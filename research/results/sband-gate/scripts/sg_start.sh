#!/bin/bash
# SPDX-License-Identifier: MIT
# Start one block's development chain with its watcher, detached:
#   SG_BLOCK=S0 bash sg_start.sh [FIRST [LAST]]
# Copies the frozen configurations and the strategy to the run root's cfg/ (first
# start), records commits and hashes in R/launch.txt, and refuses while a chain
# of this R runs. CHAIN=sg_heldout.sh starts the held-out chain the same way.
# See sg_chain.sh for the variables.
source "$(dirname "$0")/sg_env.sh"
export R=${R:-$RR/$SG_BLOCK/R}
tag=${SG_TAG:-$SG_BLOCK}
CHAIN=${CHAIN:-sg_chain.sh}
mkdir -p "$R" "$RR/$SG_BLOCK/cfg"
if [ -e "$R/chain.pid" ] && kill -0 "$(cat "$R/chain.pid")" 2> /dev/null; then
  echo "chain $(cat "$R/chain.pid") runs" >&2
  exit 2
fi
if [ -z "${CONFIG:-}" ]; then
  cp -n "$SGF/$CFGN.yaml" "$SGF/$CFGN-3c.yaml" \
    "$E2N/mk_rfi_flagging_calibrator_fields_firstpass.yaml" "$RR/$SG_BLOCK/cfg/"
fi
{
  date -Is
  echo "$CHAIN $*; tree $(git -C "$SGW" rev-parse HEAD), python/core/src $WHEEL_COMMIT"
  cat "$(dirname "$WHEEL_VENV")/build/sha256.txt"
  "$WPY" -I -c 'import hashlib, pathlib, rang; p = pathlib.Path(rang.__file__).parent; print(p, hashlib.sha256((p / "_core.abi3.so").read_bytes()).hexdigest())'
  sha256sum "$(dirname "${CONFIG:-$RR/$SG_BLOCK/cfg/x}")"/* "$SGS"/*.sh "$SGS"/*.py
  env | grep -E '^(SG_|E2N_|RR=|MS=|R=|CONFIG|INPUT|SRC|SLOT_CAP|OTHERS_GIB|PEAK_GIB|MEM_|RUN_SLOTS|CORES|E2_MIN|RANG_HEAVY)' | sort
  quota -s
} >> "$R/launch.txt" 2>&1
[ -e "$R/ALERT" ] && mv "$R/ALERT" "$R/ALERT.$(date +%s)"
nohup setsid bash "$SGS/$CHAIN" "$@" > "$R/sg-chain.out" 2>&1 < /dev/null &
pid=$!
echo "$pid" > "$R/chain.pid"
nohup setsid bash "$SGS/sg_watch.sh" "$pid" "$R" "$tag" > "$R/sg-watch.out" 2>&1 < /dev/null &
echo "chain $pid watcher $! log $R/sg-chain.log"
