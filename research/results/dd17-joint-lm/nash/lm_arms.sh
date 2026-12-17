#!/usr/bin/env bash
# DD17 A (section 5): the LM arms of DD13's QP12 (O) and DD14's QPN12 (OB), at head, in copies of the
# GS roots taken after each stage is done; the copy leaves out the GS arm's own loop directory.
. "$(dirname "$0")/env.sh"
cd $R
O=D:/rang/outputs
waitfor() { until grep -q "$1" $R/logs-stages.out; do sleep 120; done; }
lm13() {
  waitfor DD13-DONE
  mkdir -p "$W/dd13-lm"
  ( cd "$W/dd13-20261127" && tar --exclude=./loop/QP12 -cf - . ) | ( cd "$W/dd13-lm" && tar -xf - )
  export DD17_SCORED_UPDATE=joint_lm; job dd17-lm-QP12 8 20 $PY -I $(T dd13/dd13.py) loop $O/dd13-lm QP12 || echo "LM13-FAILED"
  echo LM13-DONE
}
lm14() {
  waitfor DD14-DONE
  mkdir -p "$W/dd14-lm"
  ( cd "$W/dd14-20261127" && tar --exclude=./loop/QPN12 -cf - . ) | ( cd "$W/dd14-lm" && tar -xf - )
  export DD17_SCORED_UPDATE=joint_lm; job dd17-lm-QPN12 8 20 $PY -I $(T dd14/dd14.py) loop $O/dd14-lm QPN12 || echo "LM14-FAILED"
  echo LM14-DONE
}
lm13 & lm14 & wait
echo LM-ARMS-DONE
