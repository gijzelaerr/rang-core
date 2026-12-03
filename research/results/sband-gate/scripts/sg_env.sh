# SPDX-License-Identifier: MIT
# One environment for every S-band gate job on nash (research/sband-gate.md,
# amendment 2): sourced by sg_chain.sh, sg_heldout.sh, sg_watch.sh, sg_start.sh
# and any rerun by hand, so that no call runs without its field names (UHF H's 3b
# died on missing E2N_* exports on 2026-12-01). SG_BLOCK (S0 or S1) is required.
set -u
case ${SG_BLOCK:-} in
  S0) CB=1747682474; CFGN=s0-dev; HSCANS="17 35"; FCAL_STD="Stevens-Reynolds 2016"
      export E2N_FCAL=J1939-6342 E2N_XCAL=J1331+3030 E2N_GCAL=J1311-2216 E2N_TARGET=A3528S E2N_LEAK= ;;
  S1) CB=1680455600; CFGN=s1-dev; HSCANS="43"; FCAL_STD="CARACal 2016"
      export E2N_FCAL=PKS0408-658 E2N_XCAL=3C138 E2N_GCAL=J0825-5010 E2N_TARGET=NGC2997 E2N_LEAK= ;;
  *) echo "SG_BLOCK must be S0 or S1 (is '${SG_BLOCK:-}')" >&2; exit 2 ;;
esac
export SG_BLOCK CB CFGN HSCANS FCAL_STD
source "$HOME/.rang-env.sh" > /dev/null 2>&1
export RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320
SGW=$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)
SGS=$SGW/research/results/sband-gate/scripts
SGF=$SGW/research/results/sband-gate
E2S=$SGW/research/results/e2-acceptance-scripts
E2N=$SGW/research/results/e2n-scripts
LOCK=$HOME/Github/rang/tools/heavy_lock.py
export RR=${RR:-$HOME/rang-data/outputs/20261202-sband-run}
INROOT=$HOME/rang-data/outputs/sband-gate-20261127
# the frozen wheel (research/sband-gate.md section 4, amendment 2)
WHEEL_COMMIT=6c4ee849
WHEEL_VENV=${WHEEL_VENV:-$HOME/rang-data/outputs/20261202-sband-run/wheel/venv}
WPY=$WHEEL_VENV/bin/python
PY=$WPY
STRATEGY_SHA=ce9ac66aba75c62e778eabbc951e8f9760447f7824f8fd37b26b91974ec71774
# floors: 2,000 GiB on the drive (section 8.5), and the account's quota headroom
# (hard limit 10,240 G; 840 keeps use under 9,400 G)
FLOOR=${FLOOR:-2000}
export E2_MIN_QUOTA_GIB=${E2_MIN_QUOTA_GIB:-840}
export RANG_HEAVY_LEND_MAX=${RANG_HEAVY_LEND_MAX:-0}
unset PRIORITY UG_ORACLE
# python/, core/ and src/ of this tree must be the wheel's source: e1_run.py and
# others put ROOT/python first on sys.path
tree_is_wheel() {
  git -C "$SGW" diff --quiet "$WHEEL_COMMIT" -- python core src ||
    { echo "python/ core/ src/ of $SGW differ from $WHEEL_COMMIT" >&2; return 1; }
}
# run_locked SLOTS MEM TIMEFILE GUARDLOG cmd...: one shared booking, nice 19,
# ionice idle, the disk and quota guard around the command, thread pools = slots
run_locked() {
  local slots=$1 mem=$2 tf=$3 gl=$4
  shift 4
  local pin=()
  [ -n "${CORES:-}" ] && pin=(taskset -c "$CORES")
  RAYON_NUM_THREADS=$slots OMP_NUM_THREADS=$slots python3 "$LOCK" run --no-lend --slots "$slots" --mem "$mem" -- \
    nice -n 19 ionice -c3 "${pin[@]}" /usr/bin/time -v -o "$tf" \
    "$PY" "$E2S/e2_diskguard.py" --path "$RR" --min-free-gib "$FLOOR" --log "$gl" -- "$@" < /dev/null
}
# lock_free SLOTS MEM: 0 only when a booking of that size would start at once: no exclusive
# hold, nothing waiting, and that many slots and GB unbooked. Anything unreadable is "no".
lock_free() {
  local st
  st=$(python3 "$LOCK" status 2> /dev/null) || return 1
  grep -q '^exclusive: free' <<< "$st" || return 1
  grep -q '^queue ' <<< "$st" && return 1
  [[ $st =~ shared:\ ([0-9]+)/([0-9]+)\ slots,\ ([0-9]+)[0-9.]*/([0-9]+) ]] || return 1
  [ $((BASH_REMATCH[2] - BASH_REMATCH[1])) -ge "$1" ] && [ $((BASH_REMATCH[4] - BASH_REMATCH[3])) -gt "$2" ]
}
