#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# k-parallel (research/k-parallel.md): per-term walls and CPU use of the
# calibrate stage on the dev fixtures, one arm (a venv), on nash, each run in
# its own shared hold, nice 19 + ionice -c3. The branch's dev_bench.py is the
# harness for every arm. With SPY=1 the run is also sampled by py-spy (20 Hz,
# idle frames kept, the stage's subprocess followed): which Python frame
# (kernel call or not) the time is in.
# Usage: [SPY=1] profile.sh TAG VENV THREADS FIXTURE [dev_bench args...]
set -uo pipefail
H=$(dirname "$(realpath "$0")")
WT=$(realpath "$H/../../..")
R=$HOME/rang-data/outputs/20261207-k-parallel
tag=$1 venv=$2 j=$3 fx=$4; shift 4
out=$R/$tag
[ -f "$out/bench.json" ] && exit 0
mkdir -p "$R"
spy=()
if [ -n "${SPY:-}" ]; then
  spy=(py-spy record --subprocesses --idle --rate 20 --format raw
    -o "$R/$tag.pyspy.txt" --)
fi
echo "$(date --iso-8601=seconds) start $tag"
env -u RANG_HEAVY_LOCK_HELD RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy \
  RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 \
  python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots "$j" --mem 24 -- \
  nice -n 19 ionice -c3 python3 "$H/profile_terms.py" "$out/calibrate.log" \
  "$out/run/calibrate" "$R/$tag.profile.json" -- "${spy[@]}" \
  "$venv/bin/python" "$WT/tools/dev_bench.py" "$fx" \
  --rang-core "$venv/bin/rang-core" --threads "$j" --out "$out" "$@"
echo "$(date --iso-8601=seconds) end $tag rc=$?"
