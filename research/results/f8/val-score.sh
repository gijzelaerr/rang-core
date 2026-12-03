#!/bin/bash
# F8 step 2 (research/f8-flagger.md, section 7): the complete scorer on every validation and
# development set of the class for one arm that passed its screen, then f6_verdict.
# Usage: val-score.sh ARM CLASS   (ARM in B S P A C D; its method.json at $O/ARM-CLASS/)
source $(dirname $0)/common.sh
a=$1; K=$2; R=$O/$a-$K
[ -f $R/method.json ] || { log "val-score: no $R/method.json"; exit 1; }
HA="--method $R/method.json --validation --f8-development --sarao-root $C --data-root $D --ao-sif $SIF"
if [ $K = target ]; then
  SETS="eso:10 sarao:1573212012:111 sarao:1573212012:113 sarao:1573212012:115"
  SETS="$SETS eso:1 eso:3 eso:5 eso:7 eso:9 eso:15"  # chunk 17 reported only (section 2)
  for b in "1678312253 36 40 44" "1674958551 31 35 39" "1579022459 115 117 121"; do
    set -- $b; for s in $2 $3 $4; do SETS="$SETS sarao:$1:$s"; done
  done
else
  SETS="luno:MAIN_7 sarao:1573212012:1 sarao:1573212012:3 sarao:1573212012:5"
fi
# A of a set does not depend on the arm: arms after B reuse B's (F7 D9b did the same with D7's)
[ $a != B ] && export F6_A_FROM=$O/B-$K/val
for s in $SETS; do job $a-$K-val-${s//:/-} 8 48 $PY examples/f6_heldout.py real $R/val --set $s $HA & done
[ $K = target ] && job $a-$K-val-eso-17-reported 8 48 $PY examples/f6_heldout.py real $R/val-reported --set eso:17 $HA &
job $a-$K-val-sim 4 16 $PY examples/f6_heldout.py sim $R/val --class $K $HA &
# f4sim-t's target scans, a development set (section 2; entry of 2026-12-03 in section 10)
X=""; [ $K = target ] && { job $a-$K-val-f4sim-t 4 16 $PY examples/f6_heldout.py sim $R/val-f4sim-t --class target --f8-f4sim-t $HA & X="--sim-extra f4sim-t=$R/val-f4sim-t"; }
wait
M="$a-$K-val-sim"; for s in $SETS; do M="$M $a-$K-val-${s//:/-}"; done
[ $K = target ] && M="$M $a-$K-val-f4sim-t"
finish $a-$K-val $M || exit 1  # no verdict on an incomplete set
$PY examples/f6_verdict.py $R/val-verdict.json --class $K --run $R/val --sets $(echo $SETS | tr " " ,) $X > $R/val-verdict.log 2>&1
log "$a $K verdict: $(tail -n 1 $R/val-verdict.log)"
