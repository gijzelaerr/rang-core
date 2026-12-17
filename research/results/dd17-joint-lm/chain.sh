#!/usr/bin/env bash
# The DD rebuild for DD17 (#420) on glacier, as coded: commands from research/results/ddN/*times.log.
# Stages: dd4 dd5 dd7 dd8 dd9 dd10 dd11 dd12 dd13 dd14 (dd16 separately). Usage: chain.sh STAGE...
R=D:/rang/outputs/20261215-dd17-420
O=D:/rang/outputs
J="bash $R/scripts/job.sh"
T=tools/oracles
fail() { echo "STAGE-FAILED $*" | tee -a $R/times.log; exit 1; }
waitfor() { until [ -e "$1" ]; do [ -e "$R/STOP" ] && exit 1; sleep 60; done; }
dd4() {
  [ -d $O/dd4-20261123/sub.ms ] || fail "sub.ms missing"
  $J dd4-catalogue 1 2 -- $T/dd4/catalogue.py research/results/dd4-eso137/catalogue 'D:\rang\outputs\dd4-20261123\catalogue.json' || fail dd4-catalogue
  $J dd4-setup 4 24 -- $T/dd4/dd4.py setup 'D:\rang\outputs\dd4-20261123\sub.ms' 'D:\rang\outputs\dd4-20261123\catalogue.json' $O/dd4-20261123/run-02 || fail dd4-setup
  $J dd4-DI0 8 24 -- $T/dd4/dd4.py rang $O/dd4-20261123/run-02 --di0 || fail dd4-DI0
}
dd5() {
  $J dd5-noise 4 24 -- $T/dd5/dd5.py noise $O/dd5-20261124/noise.json || fail dd5-noise
  $J dd5-sim-a 4 24 -- $T/dd5/dd5.py sim a $O/dd5-20261124/a --k $O/dd5-20261124/noise.json || fail sim-a
  $J dd5-sim-b 4 24 -- $T/dd5/dd5.py sim b $O/dd5-20261124/b --k $O/dd5-20261124/noise.json || fail sim-b
}
dd7() {
  export STAGE_WT=C:/Users/gijsm/Worktrees/rang/dd17-b-cd901174 STAGE_PY=C:/Users/gijsm/Worktrees/rang/dd17-b-cd901174/.venv/Scripts/python.exe
  $J dd7-setup 2 10 -- $T/dd7/dd7.py setup $O/dd7-20261125 || fail dd7-setup
  $J dd7-deep 8 16 -- $T/dd6/dd6.py deep $O/dd7-20261125/real $O/dd7-20261125/deep-real 8 || fail dd7-deep
  $J dd7-compose 1 4 -- $T/dd7/dd7.py compose $O/dd7-20261125 || fail dd7-compose
}
dd8() {
  # ea683d50 adds dd8.py only; its Rust and python/rang equal cd901174's, whose venv runs it
  export STAGE_WT=C:/Users/gijsm/Worktrees/rang/dd17-b-ea683d50 STAGE_PY=C:/Users/gijsm/Worktrees/rang/dd17-b-cd901174/.venv/Scripts/python.exe
  $J dd8-gates 1 4 -- $T/dd8/dd8.py gates $O/dd8-20261125 || fail dd8-gates
  $J dd8-insert 4 15 -- $T/dd8/dd8.py insert $O/dd8-20261125 || fail dd8-insert
  $J dd8-draw 2 6 -- $T/dd8/dd8.py draw $O/dd8-20261125 || echo "dd8-draw rc=$?" >> $R/times.log
}
dd9() {
  export STAGE_WT=C:/Users/gijsm/Worktrees/rang/dd17-b-fb32a6f9 STAGE_PY=C:/Users/gijsm/Worktrees/rang/dd17-b-fb32a6f9/.venv/Scripts/python.exe
  $J dd9-insertO 2 10 -- $T/dd8/dd8.py insert $O/dd9-20261126 || fail dd9-insert
  mkdir -p $O/dd9-20261126/sums
  $J dd9-sums-O-skyO 4 12 -- $T/dd9/dd9.py sums $O/dd9-20261126/O $O/dd9-20261126/O/sky.npy $O/dd9-20261126/sums/O-skyO.npz &
  $J dd9-sums-O-M0c 4 12 -- $T/dd9/dd9.py sums $O/dd9-20261126/O $O/dd7-20261125/b/sky.npy $O/dd9-20261126/sums/O-M0c.npz &
  $J dd9-sums-B-M0c 4 12 -- $T/dd9/dd9.py sums $O/dd7-20261125/b $O/dd7-20261125/b/sky.npy $O/dd9-20261126/sums/B-M0c.npz &
  wait
}
dd10() {
  local X=$O/dd10-20261126
  waitfor $O/20261103-gemclean-heldout/real/badbaselines.json
  $J dd10-insertO 2 10 -- $T/dd8/dd8.py insert $X || fail dd10-insert
  $J dd10-psf-O 4 10 -- $T/dd10/dd10.py psf $X O || fail psf
  $J dd10-psf-real 4 10 -- $T/dd10/dd10.py psf $X real || fail psf
  ( $J dd10-loop-AL 8 20 -- $T/dd10/dd10.py loop $X AL && $J dd10-loop-ALu 8 20 -- $T/dd10/dd10.py loop $X ALu ) &
  ( $J dd10-loop-AT 8 20 -- $T/dd10/dd10.py loop $X AT && $J dd10-loop-RL 8 20 -- $T/dd10/dd10.py loop $X RL && \
    $J dd10-AX 8 20 -- $T/dd10/dd10.py point $X AX-OX-gs O $X/O/sky.npy gauss-seidel ) &
  wait
  $J dd10-score 1 4 -- $T/dd10/dd10.py score $X || fail dd10-score
}
# #531 ruling: DD16 needs R-Q6 on glacier (G1 is bitwise); DD10/DD11 prep at head, R-Q6 loop only
rq6() {
  unset STAGE_WT STAGE_PY
  local X=$O/dd10-20261126 Y=$O/dd11-20261126
  $J g-dd10-insertO 2 10 -- $T/dd8/dd8.py insert $X || fail g-dd10-insert
  $J g-dd10-psf-O 4 10 -- $T/dd10/dd10.py psf $X O || fail psf
  $J g-dd10-psf-real 4 10 -- $T/dd10/dd10.py psf $X real || fail psf
  rq6b
}
# R-Q6 from DD11's reuse on (DD10's loop prefixes ALu/AT/AL cycles 0-2 copied from nash first)
rq6b() {
  unset STAGE_WT STAGE_PY
  local Y=$O/dd11-20261126
  $J g-dd11-reuse 1 2 -- $T/dd11/dd11.py reuse $Y || fail reuse
  $J g-dd11-insertO 2 10 -- $T/dd8/dd8.py insert $Y || fail insert
  $J g-dd11-setup 1 2 -- $T/dd11/dd11.py setup $Y || fail setup
  $J g-dd11-psf-O 4 10 -- $T/dd11/dd11.py psf $Y O || fail psf
  $J g-dd11-psf-real 4 10 -- $T/dd11/dd11.py psf $Y real || fail psf
  $J g-dd11-loop-R-Q6 8 20 -- $T/dd11/dd11.py loop $Y R-Q6 || fail R-Q6
  echo RQ6-DONE
}
dd11() {
  local X=$O/dd11-20261126
  $J dd11-reuse 1 2 -- $T/dd11/dd11.py reuse $X || fail reuse
  $J dd11-insertO 2 10 -- $T/dd8/dd8.py insert $X || fail insert
  $J dd11-setup 1 2 -- $T/dd11/dd11.py setup $X || fail setup
  $J dd11-psf-O 4 10 -- $T/dd11/dd11.py psf $X O || fail psf
  $J dd11-psf-real 4 10 -- $T/dd11/dd11.py psf $X real || fail psf
  ( $J dd11-loop-Q6 8 20 -- $T/dd11/dd11.py loop $X Q6 && $J dd11-loop-AT6 8 20 -- $T/dd11/dd11.py loop $X AT6 ) &
  $J dd11-loop-R-Q6 8 20 -- $T/dd11/dd11.py loop $X R-Q6 &
  wait
  $J dd11-score 1 4 -- $T/dd11/dd11.py score $X || fail dd11-score
}
dd12() {
  local X=$O/dd12-20261126
  $J dd12-reuse 1 2 -- $T/dd12/dd12.py reuse $X || fail reuse
  $J dd12-insertO 2 10 -- $T/dd8/dd8.py insert $X || fail insert
  $J dd12-setup 1 2 -- $T/dd12/dd12.py setup $X || fail setup
  $J dd12-psf-O 4 10 -- $T/dd12/dd12.py psf $X O || fail psf
  $J dd12-loop-Q12 8 20 -- $T/dd12/dd12.py loop $X Q12 || fail Q12
}
dd13() {
  local X=$O/dd13-20261127
  waitfor $O/dd12-20261126/loop/Q12/cycle-6/info.json
  $J dd13-reuse 1 2 -- $T/dd13/dd13.py reuse $X || fail reuse
  $J dd13-insertO 2 10 -- $T/dd8/dd8.py insert $X || fail insert
  $J dd13-setup 1 2 -- $T/dd12/dd12.py setup $X || fail setup
  $J dd13-psf-O 4 10 -- $T/dd12/dd12.py psf $X O || fail psf
  $J dd13-psf-real 4 10 -- $T/dd12/dd12.py psf $X real || fail psf
  $J dd13-loop-QP12 8 20 -- $T/dd13/dd13.py loop $X QP12 || fail QP12
}
dd14() {
  local X=$O/dd14-20261127
  waitfor $O/dd13-20261127/psf/O.json
  $J dd14-beam 1 4 -- $T/dd14/dd14.py beam $X || fail beam
  $J dd14-apertures 2 6 -- $T/dd14/dd14.py apertures $X || fail apertures
  $J dd14-gateo 2 16 -- $T/dd14/dd14.py gateo $X || fail gateo
  $J dd14-insert 2 16 -- $T/dd14/dd14.py insert $X || fail insert
  $J dd14-psf 4 10 -- $T/dd14/dd14.py psf $X || fail psf
  # Q12 reads none of DD13's loops; it starts before gate R14, which needs QP12's cycles 10-11.
  $J dd14-loop-Q12 8 20 -- $T/dd14/dd14.py loop $X Q12 &
  waitfor $O/dd13-20261127/loop/QP12/cycle-12/info.json
  $J dd14-gater 4 16 -- $T/dd14/dd14.py gater $X || fail gater
  waitfor $O/dd14-20261127/loop/Q12/cycle-6/info.json
  $J dd14-loop-QPN12 8 20 -- $T/dd14/dd14.py loop $X QPN12 || fail QPN12
  wait
}
for s in "$@"; do
  case $s in
    tail) dd12 & dd13 & dd14 & wait ;;
    *) $s ;;
  esac
  echo "STAGE-DONE $s $(date -Iseconds)" >> $R/times.log
done
