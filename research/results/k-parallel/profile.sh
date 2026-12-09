#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# k-parallel (research/k-parallel.md): per-term walls and CPU use of the
# calibrate stage on the dev fixtures, one arm (a venv), on nash, each run in
# its own shared hold, nice 19 + ionice -c3. The branch's dev_bench.py is the
# harness for every arm. With SPY=1 each stage is also sampled by py-spy:
# which Python frame (kernel call or not) the time is in (pyspy_split.py).
# Usage: [SPY=1] profile.sh TAG VENV THREADS FIXTURE [dev_bench args...]
set -uo pipefail
H=$(dirname "$(realpath "$0")")
WT=$(realpath "$H/../../..")
R=$HOME/rang-data/outputs/20261207-k-parallel
tag=$1 venv=$2 j=$3 fx=$4; shift 4
out=$R/$tag
[ -f "$out/bench.json" ] && exit 0
mkdir -p "$R"
rc_bin=$venv/bin/rang-core
if [ -n "${SPY:-}" ]; then
  # py-spy does not follow dev_bench.py's stage through /usr/bin/time, so
  # dev_bench.py gets a rang-core that runs the real one under py-spy
  # (10 Hz, idle frames, not pausing the process). The python beside it lets
  # dev_bench.py read the venv's version as it does beside the real one.
  w=$R/$tag.wrap
  mkdir -p "$w"
  ln -sf "$venv/bin/python" "$w/python"
  printf '%s\n' '#!/usr/bin/env bash' \
    "exec py-spy record --subprocesses --idle --nonblocking --rate 10 --format raw -o \"$R/$tag.pyspy.txt\" -- \"$venv/bin/rang-core\" \"\$@\"" \
    > "$w/rang-core"
  chmod +x "$w/rang-core"
  rc_bin=$w/rang-core
fi
echo "$(date --iso-8601=seconds) start $tag"
env -u RANG_HEAVY_LOCK_HELD RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy \
  RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 \
  python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots "$j" --mem 24 -- \
  nice -n 19 ionice -c3 python3 "$H/profile_terms.py" "$out/calibrate.log" \
  "$out/run/calibrate" "$R/$tag.profile.json" -- \
  "$venv/bin/python" "$WT/tools/dev_bench.py" "$fx" \
  --rang-core "$rc_bin" --threads "$j" --out "$out" "$@"
echo "$(date --iso-8601=seconds) end $tag rc=$?"
