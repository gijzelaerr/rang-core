#!/usr/bin/env bash
# DD10 -> DD14 as coded, each at its recorded commit (amendment 2) (commands from research/results/ddN/times.log), several 8-slot lanes.
. "$(dirname "$0")/env.sh"
cd $R
O=D:/rang/outputs
py() { $PY -I "$@"; }
# waitfor FILE: block until it exists
waitfor() { until [ -e "$1" ]; do sleep 60; done; }
fail() { echo "STAGE-FAILED $*"; exit 1; }
stage=${1:-all}
# amendment 2, #531 ruling: the stages run at head (no gemclean CLI step; -multiscale-double has nothing to apply to)
use() { SRC=$R/src; PY="$SRC/.venv/bin/python"; echo "$2 at head (src $(git -C $SRC rev-parse --short HEAD)); stage commit $1 not used (#531 ruling)" >> $R/times.log; }

dd10() {
  use e9ea1200 dd10
  local X=$O/dd10-20261126
  [ -f "$W/dd10-20261126/O/build.json" ] || job dd10-insert 2 10 $PY -I $(T dd8/dd8.py) insert $X || fail dd10-insert
  job dd10-psf-O 4 10 $PY -I $(T dd10/dd10.py) psf $X O || fail psf
  job dd10-psf-real 4 10 $PY -I $(T dd10/dd10.py) psf $X real || fail psf
  ( job dd10-loop-AL 8 20 $PY -I $(T dd10/dd10.py) loop $X AL && job dd10-loop-ALu 8 20 $PY -I $(T dd10/dd10.py) loop $X ALu ) &
  job dd10-loop-AT 8 20 $PY -I $(T dd10/dd10.py) loop $X AT &
  job dd10-loop-RL 8 20 $PY -I $(T dd10/dd10.py) loop $X RL &
  job dd10-AX 8 20 $PY -I $(T dd10/dd10.py) point $X AX-OX-gs O $X/O/sky.npy gauss-seidel &
  wait
  job dd10-score 1 4 $PY -I $(T dd10/dd10.py) score $X || fail dd10-score
  echo DD10-DONE
}
dd11() {
  use 76ce0d67 dd11
  local X=$O/dd11-20261126
  job dd11-reuse 1 2 $PY -I $(T dd11/dd11.py) reuse $X || fail reuse
  [ -f "$W/dd11-20261126/O/build.json" ] || job dd11-insert 2 10 $PY -I $(T dd8/dd8.py) insert $X || fail insert
  job dd11-setup 1 2 $PY -I $(T dd11/dd11.py) setup $X || fail setup
  job dd11-psf-O 4 10 $PY -I $(T dd11/dd11.py) psf $X O || fail psf
  job dd11-psf-real 4 10 $PY -I $(T dd11/dd11.py) psf $X real || fail psf
  job dd11-loop-Q6 8 20 $PY -I $(T dd11/dd11.py) loop $X Q6 &
  job dd11-loop-R-Q6 8 20 $PY -I $(T dd11/dd11.py) loop $X R-Q6 &
  job dd11-loop-AT6 8 20 $PY -I $(T dd11/dd11.py) loop $X AT6 &
  wait
  job dd11-score 1 4 $PY -I $(T dd11/dd11.py) score $X || fail dd11-score
  echo DD11-DONE
}
dd12() {
  use b407c198 dd12
  local X=$O/dd12-20261126
  job dd12-reuse 1 2 $PY -I $(T dd12/dd12.py) reuse $X || fail reuse
  [ -f "$W/dd12-20261126/O/build.json" ] || job dd12-insert 2 10 $PY -I $(T dd8/dd8.py) insert $X || fail insert
  job dd12-setup 1 2 $PY -I $(T dd12/dd12.py) setup $X || fail setup
  job dd12-psf-O 4 10 $PY -I $(T dd12/dd12.py) psf $X O || fail psf
  job dd12-loop-Q12 8 20 $PY -I $(T dd12/dd12.py) loop $X Q12 || fail Q12
  echo DD12-DONE
}
dd13() {
  use 4521ab8c dd13
  local X=$O/dd13-20261127
  waitfor "$W/dd12-20261126/loop/Q12/cycle-6/info.json"
  job dd13-reuse 1 2 $PY -I $(T dd13/dd13.py) reuse $X || fail reuse
  [ -f "$W/dd13-20261127/O/build.json" ] || job dd13-insert 2 10 $PY -I $(T dd8/dd8.py) insert $X || fail insert
  job dd13-setup 1 2 $PY -I $(T dd12/dd12.py) setup $X || fail setup
  job dd13-psf-O 4 10 $PY -I $(T dd12/dd12.py) psf $X O || fail psf
  job dd13-psf-real 4 10 $PY -I $(T dd12/dd12.py) psf $X real || fail psf
  echo DD13-PREP-DONE
  job dd13-loop-QP12 8 20 $PY -I $(T dd13/dd13.py) loop $X QP12 || fail QP12
  echo DD13-DONE
}
dd14() {
  use e2b57a3a dd14
  local X=$O/dd14-20261127
  waitfor "$W/dd13-20261127/psf/O.json"
  job dd14-beam 1 4 $PY -I $(T dd14/dd14.py) beam $X || fail beam
  job dd14-apertures 2 6 $PY -I $(T dd14/dd14.py) apertures $X || fail apertures
  job dd14-gateo 2 16 $PY -I $(T dd14/dd14.py) gateo $X || fail gateo
  job dd14-insert 2 16 $PY -I $(T dd14/dd14.py) insert $X || fail insert
  job dd14-psf 4 10 $PY -I $(T dd14/dd14.py) psf $X || fail psf
  # Q12 depends on none of DD13's loops: started before gate R14 (which needs QP12 cycles 10-11)
  job dd14-loop-Q12 8 20 $PY -I $(T dd14/dd14.py) loop $X Q12 &
  waitfor "$W/dd13-20261127/loop/QP12/cycle-12/info.json"
  job dd14-gater 4 16 $PY -I $(T dd14/dd14.py) gater $X || fail gater
  waitfor "$W/dd14-20261127/loop/Q12/cycle-6/info.json"
  job dd14-loop-QPN12 8 20 $PY -I $(T dd14/dd14.py) loop $X QPN12 || fail QPN12
  wait
  echo DD14-DONE
}
case $stage in
  all) dd10; dd11; (dd12) & (dd13) & (dd14) & wait; echo STAGES-DONE ;;
  *) $stage ;;
esac
