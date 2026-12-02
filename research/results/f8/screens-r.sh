#!/bin/bash
# F8 section 7 step 1, the R screens beside the G-drop screens of val-bsp.sh / val-ac.sh (kept
# separate so the running chains' scripts are not edited under bash): for every arm and class,
# once its method.json exists, R5 on ESO137 chunk 7 >= 0.84 (targets) or R3 on LUNO MAIN_7
# <= 1.35 within its lower bound (calibrators), by examples/f8_screen_r.py.
source $(dirname $0)/common.sh
one(){ a=$1; K=$2; R=$O/$a-$K
  until [ -f $R/method.json ]; do [ -f $O/$a-$K.abandoned ] && return 0
    up="$a"; case $a in S|P|C) up="$a B";; esac
    for x in $up; do for y in shards-validation shards-train train tau; do
      [ -f $O/$x-$K-$y.failed ] && { log "screens-r: $x-$K-$y failed, $a-$K not screened"; return 1; }; done; done
    sleep 600; done
  if [ $K = target ]; then
    job $a-$K-screen-r5-eso-7 8 48 $PY examples/f8_screen_r.py $R/screen-r5-eso-7.json --method $R/method.json --set eso:7 --r5-min 0.84 --flags-from $FLT --data-root $D --sarao-root $C --ao-sif $SIF --f8-development
  else
    job $a-$K-screen-r3-luno-7 8 48 $PY examples/f8_screen_r.py $R/screen-r3-luno-MAIN_7.json --method $R/method.json --set luno:MAIN_7 --r3-max 1.35 --flags-from $FLC --data-root $D --ao-sif $SIF
  fi; }
for a in B S P A A0 C; do for K in target calibrator; do one $a $K & done; done
M=""; for a in B S P A A0 C; do M="$M $a-target-screen-r5-eso-7 $a-calibrator-screen-r3-luno-7"; done
wait; finish screens-r $M
