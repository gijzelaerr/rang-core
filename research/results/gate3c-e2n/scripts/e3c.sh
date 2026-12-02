#!/bin/bash
# SPDX-License-Identifier: MIT
# Gate 3c on E2-N with an unbinding cap, and #49's copy share (research/gate3c-e2n.md).
# Self-driving on nash; each step leaves $R/done/<step>, so a second start resumes.
# Every step goes through the deployed heavy lock under nice 19 / ionice idle, and is
# submitted only with 8 slots and 32 GB of headroom left for the UHF gate (section 6, A1).
#   nohup bash e3c.sh >> $R/e3c.out 2>&1 &
set -u
W=$(cd "$(dirname "$0")/../../../.." && pwd)          # this branch's worktree on nash
S3=$W/research/results/gate3c-e2n/scripts
H=$W/research/results/gate3c-rerun                     # g3r.py, unchanged
A=$W/research/results/gate3c-compact-avg               # 7.1's archive (c3 entry, U's argv)
F=$W/research/results/e2n-followup/scripts
E=$W/research/results/e2n-scripts
D0=$W/research/results/dl0-profile/scripts
SC=$W/research/results/e2-acceptance-scripts
LOCK=$HOME/Github/rang/tools/heavy_lock.py
SRC=$HOME/rang-data/outputs/e2n-20261116              # read only
R=${R:-$HOME/rang-data/outputs/20261129-e2n-3c}
MS=$R/e2n.ms
PY=$HOME/Github/rang/.venv/bin/python                  # scripts and scorer (as 7.1)
B=$HOME/Build/tmp/20261129-e2n
WPY=$B/venv/bin/python                                  # current main's rang
HEAD_SLOTS=8
HEAD_MEM=32
WALL_CAP_S=$((60 * 3600))
mkdir -p "$R/done" "$B"
LOG=$R/steps.log
note() { echo "$(date -Is) $*" | tee -a "$R/e3c.log"; }
did() { [ -e "$R/done/$1" ]; }
mark() { touch "$R/done/$1"; note "done $1"; }
status() {
  {
    echo "# e2n-3c on nash — $(date '+%Y-%m-%d %H:%M %Z')"
    echo "- $*"
    echo "- done: $(ls "$R/done" 2>/dev/null | tr '\n' ' ')"
    tail -n 4 "$LOG" 2>/dev/null | sed 's/^/- /'
  } > "$R/status.md"
}
source "$HOME/.rang-env.sh" >/dev/null 2>&1

room() {  # slots mem: 0 when no ticket waits and the headroom stays after this booking
  local out used cap mu mc
  out=$(python3 "$LOCK" status --sample 1 2>/dev/null) || return 1
  echo "$out" | grep -q '^queue ' && return 1
  read -r used cap mu mc < <(echo "$out" | sed -nE 's#^shared: ([0-9]+)/([0-9]+) slots, ([0-9.]+)/([0-9.]+) GB.*#\1 \2 \3 \4#p')
  [ -n "${used:-}" ] || return 1
  awk -v u="$used" -v c="$cap" -v mu="$mu" -v mc="$mc" -v s="$1" -v m="$2" \
    -v hs="$HEAD_SLOTS" -v hm="$HEAD_MEM" 'BEGIN { exit !((c - u - s) >= hs && (mc - mu - m) >= hm) }'
}
waitroom() {
  until room "$1" "$2"; do
    status "waiting for headroom: $1 slots, $2 GB (+$HEAD_SLOTS slots, +$HEAD_MEM GB for the UHF gate)"
    sleep 300
  done
}
step() {  # name slots mem [--no-lend] command...  (timed, peak RSS by /usr/bin/time -v)
  local name=$1 slots=$2 mem=$3; shift 3
  local lend=()
  if [ "${1:-}" = --no-lend ]; then lend=(--no-lend); shift; fi
  waitroom "$slots" "$mem"
  status "running $name ($slots slots, $mem GB)"
  echo "$(date -Is) START $name slots=$slots mem=$mem ${lend[*]}" >> "$LOG"
  local t0; t0=$(date +%s)
  RAYON_NUM_THREADS=$slots OMP_NUM_THREADS=$slots \
    python3 "$LOCK" run --slots "$slots" --mem "$mem" "${lend[@]}" -- \
    nice -n 19 ionice -c3 /usr/bin/time -v -o "$R/$name.time" timeout "$WALL_CAP_S" "$@" \
    > "$R/$name.step.out" 2>&1 < /dev/null
  local rc=$?
  echo "$(date -Is) END $name rc=$rc $(( $(date +%s) - t0 ))s" >> "$LOG"
  return $rc
}
G="$PY $H/g3r.py"
X="$PY $S3/e3c.py"

# 1. current main's wheel and venv (the branch adds notes and scripts only)
if ! did wheel; then
  rm -rf "$B/wheel" "$B/venv"
  step wheel-build 8 12 bash -c "cd '$W' && '$PY' tools/wheel/build.py '$B/wheel'" || { note "wheel build failed"; exit 2; }
  step wheel-venv 2 4 bash -c "uv venv -q -p 3.14 '$B/venv' && uv pip install -q -p '$WPY' \$(ls '$B'/wheel/dist/rang_core-*.whl)'[imaging]' psutil" \
    || { note "wheel venv failed"; exit 2; }
  "$WPY" - "$W" > "$R/wheel.json" <<'EOF' || { note "wheel record failed"; exit 2; }
import hashlib, json, subprocess, sys
import rang, rang._core as c
w = sys.argv[1]
head = subprocess.run(["git", "-C", w, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
base = subprocess.run(["git", "-C", w, "merge-base", "HEAD", "origin/main"], capture_output=True, text=True).stdout.strip()
diff = subprocess.run(["git", "-C", w, "diff", "--stat", base, "HEAD", "--", "python", "core", "src"],
                      capture_output=True, text=True).stdout.strip()
print(json.dumps({"branch_head": head, "main_base": base, "code_diff_against_main": diff,
                  "version": getattr(rang, "__version__", None),
                  "extension_sha256": hashlib.sha256(open(c.__file__, "rb").read()).hexdigest()}, indent=1))
EOF
  mark wheel
fi
# oracle record: the SIF and WSClean's version inside it (section 2)
if ! did oracle; then
  SIF=$HOME/rang-data/oracle-images/rang-o-casa_6.7.6.14.sif
  { sha256sum "$SIF"; apptainer exec --containall "$SIF" sh -c 'wsclean --version; sha256sum $(command -v wsclean)'; }     > "$R/oracle.txt" 2>&1 || { note "oracle record failed"; exit 2; }
  mark oracle
fi
# 2. own copy of the MS, its 9.1 FLAG hash, flags put back to the flag stage's output (dl0 2.2)
did copy || { step copy 1 4 cp -a "$SRC/e2n.ms" "$SRC/e2n.ms.flagversions" "$R/" && mark copy; } || { note "copy failed"; exit 2; }
did hash-copy || { step hash-copy 1 4 "$PY" "$F/fu_hash.py" "$MS" "$W/research/results/e2n/flaghash-input.json" "$R/copy-hash.json" && mark hash-copy; } \
  || { note "copy hash differs from 9.1"; exit 2; }
did restore || { step restore 1 8 "$WPY" "$D0/dl0_restore.py" "$MS" rang_calibrate_20261117T022650Z "$R/restore.json" && mark restore; } \
  || { note "restore failed"; exit 2; }
# 3. E2-N's frozen configuration, stages calibrate, apply, selfcal (dl0's route)
if ! did cfg; then
  mkdir -p "$R/cfg"
  cp "$E/e2n.yaml" "$E/mk_rfi_flagging_calibrator_fields_firstpass.yaml" "$R/cfg/"
  sed -i 's/^  stages: \[flag, calibrate, apply, image, selfcal\]$/  stages: [calibrate, apply, selfcal]/' "$R/cfg/e2n.yaml"
  grep -q '^  stages: \[calibrate, apply, selfcal\]$' "$R/cfg/e2n.yaml" || { note "cfg edit failed"; exit 2; }
  sha256sum "$R/cfg/"* > "$R/cfg.sha256"
  mark cfg
fi
# 4. the run: #49's timing (--no-lend) and the 1GC data for #7 (CORRECTED_1GC)
if ! did run; then
  ( cd "$R/cfg" && step run 12 48 --no-lend "$WPY" -m rang.core_cli run "$R/cfg/e2n.yaml" "$MS" --run-dir "$R/run" ) \
    || { note "run failed"; exit 2; }
  mark run
fi
did s49 || { $X s49 "$R/run" "$R/s49.json" && mark s49; } || { note "s49 failed"; exit 2; }
# 5. imaging state: FLAG as apply left it, CORRECTED_1GC as CORRECTED_DATA, unit weights
did imgstate || { step imgstate 1 8 $X imgstate "$MS" "$R/run" "$R" "$R/imgstate.json" && mark imgstate; } \
  || { note "imgstate failed"; exit 2; }
did unit || { step unit 1 4 $G unit "$MS" "$R" && mark unit; } || { note "unit failed"; exit 2; }
# 6. c3 entry (7.1's, -niter 10000000) and G's argv against 7.1's U
did c3 || { $X c3 "$R" "$A" > "$R/c3.argv" && mark c3; } || { note "c3 failed"; exit 2; }
did argvdiff || { $X argvdiff "$R" "$MS" "$A/d-clean-gemclean-run.json" "$R/argvdiff.json" && mark argvdiff; } \
  || { note "G's argv differs from 7.1's U beyond -name, -niter and the MS"; exit 2; }
# W2's root: the same c3 entry, its own ws-n
mkdir -p "$R/w2" && ln -sfn "$R/c3" "$R/w2/c3"
# 7. the dirty pair: V1
if ! did dirty; then
  step ws-n-dirty 4 24 $G wsclean "$MS" "$R" n dirty 4 || { note "ws-n-dirty failed"; exit 2; }
  step d-dirty 12 64 $G gemclean "$MS" "$R" d-dirty "$WPY" || { note "d-dirty failed"; exit 2; }
  step score-d-dirty 1 24 "$PY" "$SC/e2_score3c_a.py" "$R/d-dirty" "$R/ws-n" "$R/g3c-d-dirty.json" --dirty-only || exit 2
  "$PY" - "$R/g3c-d-dirty.json" > "$R/v1.json" <<'EOF' || { note "V1 not met: no reading"; exit 3; }
import json, sys
d = json.load(open(sys.argv[1]))["dirty"]["max_over_peak"]
print(json.dumps({"dirty_linf": d, "limit": 1e-5, "run_7_1": 1.132e-6, "met": d <= 1e-5}))
sys.exit(0 if d <= 1e-5 else 1)
EOF
  mark dirty
fi
# 8. the clean arms: G and W1 as soon as each has headroom, then W2
if ! did clean; then
  did ws-n-clean || { step ws-n-clean 8 48 $G wsclean "$MS" "$R" n clean 8 && mark ws-n-clean; } & a=$!
  sleep 600
  did d-clean || { step d-clean 12 96 $G gemclean "$MS" "$R" d-clean "$WPY" && mark d-clean; } & b=$!
  sleep 600
  did w2-clean || { step w2-clean 8 48 $G wsclean "$MS" "$R/w2" n clean 8 && mark w2-clean; } & c=$!
  wait $a; ra=$?; wait $b; rb=$?; wait $c; rc=$?
  [ $ra = 0 ] && [ $rb = 0 ] && [ $rc = 0 ] || { note "clean jobs rc $ra $rb $rc (124: wall cap)"; exit 2; }
  $G logcheck "$R" ws-n-clean
  $G logcheck "$R/w2" ws-n-clean
  mark clean
fi
# 9. scores and the reading
did score-w1 || { step score-w1 1 24 "$PY" "$SC/e2_score3c_a.py" "$R/d-clean" "$R/ws-n" "$R/g3c-w1.json" && mark score-w1; } || exit 2
# W2's root holds clean products only; the scorer's dirty block reads W1's dirty FITS
for f in "$R"/ws-n/*-dirty-*-dirty.fits; do ln -sfn "$f" "$R/w2/ws-n/$(basename "$f")"; done
did score-w2 || { step score-w2 1 24 "$PY" "$SC/e2_score3c_a.py" "$R/d-clean" "$R/w2/ws-n" "$R/g3c-w2.json" && mark score-w2; } || exit 2
did read || { step read 1 32 $X read "$R" "$MS" "$R/reading.json" && mark read; } || exit 2
status "finished: reading.json and s49.json written"
note "finished"
