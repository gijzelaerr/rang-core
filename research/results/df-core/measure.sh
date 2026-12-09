#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# df-core (issues #80, #92): dev-cal for main at the branch's base (venv-base)
# and the branch (venv-branch), two runs each, and one branch run with
# skip_filled_b on Xf and Df; each run in its own shared 8-slot hold, nice 19
# + ionice -c3, with per-term walls from k-parallel's profile_terms.py. The
# branch's dev_bench.py is the harness for every arm. Run on nash with nohup.
# Usage: measure.sh WORKTREE   (the branch checkout)
set -uo pipefail
WT=$(realpath "$1")
B=$HOME/Build/tmp/20261209-df-core
R=$B/runs
M=$B/venv-base; N=$B/venv-branch
mkdir -p "$R"
ON='calibrate.polcal.terms=[
 {type: Gpol, name: Gpol, solint: 60s, calmode: p, parang: true, preapply: [K, G, B], interp: [linear, linear, linear]},
 {type: KCROSS, name: Kcross, solint: inf, parang: true, preapply: [K, G, B, Gpol], interp: [linear, linear, linear, linear]},
 {type: Xf, name: Xf, solint: inf, combine: scan, parang: true, skip_filled_b: true, preapply: [K, G, B, Gpol, Kcross], interp: [linear, linear, linear, linear, nearest]},
 {type: Df, name: Df, field: [fcal], solint: inf, combine: scan, parang: true, skip_filled_b: true, clip: [-0.6, 0.6], preapply: [K, G, B, Kcross, Xf], interp: [linear, linear, linear, nearest, nearest]}]'
p() {
  local tag=$1 venv=$2; shift 2
  local out=$R/$tag
  [ -f "$out/bench.json" ] && return 0
  echo "$(date --iso-8601=seconds) start $tag"
  env -u RANG_HEAVY_LOCK_HELD python3 "$HOME/Github/rang/tools/heavy_lock.py" run \
    --slots 8 --mem 16 -- nice -n 19 ionice -c3 \
    python3 "$WT/research/results/k-parallel/profile_terms.py" "$out/calibrate.log" \
    "$out/run/calibrate" "$R/$tag.profile.json" -- \
    "$venv/bin/python" "$WT/tools/dev_bench.py" dev-cal \
    --rang-core "$venv/bin/rang-core" --threads 8 --out "$out" "$@"
  echo "$(date --iso-8601=seconds) end $tag rc=$?"
}
p base-1 "$M" & p branch-1 "$N" & p on-1 "$N" --set "$ON" &
wait
p base-2 "$M" & p branch-2 "$N" &
wait
echo "$(date --iso-8601=seconds) measure done"
