#!/bin/bash
# caracal-compare-430 row R0s (amendment 7), nash shared 16-slot holds, nice 19.
# R0's K and R run directories are reused (symlinks); arm Q is rerun with WSClean 3.7
# -major-iteration-mode single in all three images.
#   a: arm Q, post kq (then commit post/bounds.json before stage b reads R)
#   p: the plant test's copies and images for arms K and R (independent of Q)
#   b: post r (R as run against the new bounds), R's calibration diagnostic, the plant
#      test for arm Q and the control, the readings
#   s: amendment 10: arm R rerun in R0s's own R/ (no longer R0's symlink, renamed
#      R-r0-dual-link) with GeMClean -major-iteration-mode single on the 59f73c17 build,
#      then post r; the dual post-r files and steps rows were set aside first in
#      post/r-dual-7973a34c/ (score-R.ms, made from K's base, is reused)
#   setsid nohup bash chain.sh STAGE >> chain-STAGE.log 2>&1 &
set -u
R0=/home/gijs/rang-data/outputs/20261214-caracal-compare-R0/runs
R=/home/gijs/rang-data/outputs/20261216-caracal-compare-R0s/runs
S=/home/gijs/rang-data/outputs/20261214-caracal-compare-S0
H=/home/gijs/Worktrees/rang/caracal-430-r2/research/results/caracal-compare-430
export PY=$S/venv/bin/python BPY=$S/bdsf-venv/bin/python RANG_VENV=$S/venv
L="python3 /home/gijs/Github/rang/tools/heavy_lock.py run --slots 16"
NI="nice -n 19 ionice -c3"
PL=$R/plant; POS=$H/R0s/plant-positions.json
log() { echo "$(date --iso-8601=seconds) $*"; }
once() {  # NAME MEM_GB CMD...: one hold, skipped when NAME.ok exists
  local n=$1 m=$2; shift 2
  [ -f "$R/$n.ok" ] && return 0
  log "start $n (16 slots $m GB)"
  $L --mem "$m" -- $NI /usr/bin/time -v -o "$R/$n.time" "$@" > "$R/$n.log" 2>&1; rc=$?
  log "end $n rc=$rc"; [ $rc = 0 ] && touch "$R/$n.ok"; return $rc
}
img() { once "img-$1-$2-$3" "$4" "$H/plant-img.sh" "$2" "$PL/$1-$2-$3/img" "$5" "$6"; }
route() {  # ARM ROUTE SRC_MS COPY_MS MEM: unplanted and planted images, catalogue, measure, read
  local a=$1 rt=$2 src=$3 cp=$4 m=$5 p=$PL/$1-$2
  img "$a" "$rt" u "$m" "$src" CORRECTED_DATA || return 1
  img "$a" "$rt" p "$m" "$cp" DATA || return 1
  once "read-$a-$rt" 16 bash -c "'$BPY' '$H/../flux-gap-65/flux.py' bdsf '$p-p/img' '$p-p/cat.json' && \
    '$PY' '$H/plant.py' measure '$p-p/img' '$p-u/img' '$p-p/cat.json' '$POS' '$p-measure.json' && \
    '$PY' '$H/plant.py' read '$p-measure.json' '$p-read.json'"
}
inject() {  # ARM SRC_MS
  once "inject-$1" 16 "$PY" "$H/plant.py" inject "$2" "$PL/$1.ms" "$POS" "$PL/inject-$1.json" --threads 16
}
mkdir -p "$R" "$PL"
[ -e "$R/K" ] || ln -s "$R0/K" "$R/K"
[ -e "$R/R" ] || ln -s "$R0/R" "$R/R"
KMS=$R/K/msdir/base-ILTJ153010-corr.ms
case ${1:-} in
  a)
    if [ ! -f "$R/Q.ok" ]; then
      log "start Q"; $L --mem 96 -- "$H/timed.sh" R0s Q "$R"; rc=$?
      log "end Q rc=$rc"; [ $rc = 0 ] || exit $rc; touch "$R/Q.ok"
    fi
    once post-kq 64 "$H/post.sh" R0s "$R" kq && log R0s-KQ-DONE ;;
  p)
    inject K "$KMS" && once signcheck 32 bash -c "'$H/plant-img.sh' dirty '$PL/sign/img' '$PL/K.ms' DATA && \
      '$PY' '$H/plant.py' signcheck '$PL/sign/img-dirty.fits' '$POS' '$PL/signcheck.json'" || exit 1
    route K wsc36 "$KMS" "$PL/K.ms" 100 || exit 1
    inject R "$R/R/run.ms" || exit 1
    route R gem "$R/R/run.ms" "$PL/R.ms" 56 || exit 1
    route R wsc37s "$R/R/run.ms" "$PL/R.ms" 100 && log R0s-P-DONE ;;
  b)
    once post-r 64 "$H/post.sh" R0s "$R" r || exit 1
    once diag 16 "$H/R0s/diag.sh" "$R" || exit 1
    inject Q "$R/Q/run.ms" || exit 1
    route Q wsc37s "$R/Q/run.ms" "$PL/Q.ms" 100 || exit 1
    route Q wsc37d "$R/Q/run.ms" "$PL/Q.ms" 100 || exit 1
    "$PY" "$H/plant.py" discriminate "$PL/Q-wsc37d-measure.json" "$PL/Q-wsc37s-measure.json" "$PL/discriminate.json" \
      && log R0s-B-DONE ;;
  s)
    export RANG_VENV=/home/gijs/rang-data/outputs/20261216-caracal-compare-R2/venv-single
    [ "$(cat "$RANG_VENV/BUILD_COMMIT" 2>/dev/null)" = 59f73c17451b00c8659f8e1f8c31ea1346ff8d57 ] || { log "no 59f73c17 build in $RANG_VENV"; exit 1; }
    [ -d "$R/R" ] && [ ! -L "$R/R" ] || { log "R is not R0s's own directory"; exit 1; }
    [ -f "$R/post/r-dual-7973a34c/steps.tsv" ] || { log "dual post r not set aside"; exit 1; }
    if [ ! -f "$R/R.ok" ]; then
      log "start R (16 slots 48 GB)"; $L --mem 48 -- "$H/timed.sh" R0s R "$R"; rc=$?
      log "end R rc=$rc"; [ $rc = 0 ] || exit $rc; touch "$R/R.ok"
    fi
    once post-r-single 64 "$H/post.sh" R0s "$R" r && log R0s-S-DONE ;;
  *) echo "stage a|p|b|s"; exit 2 ;;
esac
