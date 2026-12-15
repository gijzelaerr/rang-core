#!/usr/bin/env bash
# The recipe's chain to cal2.ms (research/gemclean-heldout.md sections 4-5,
# research/results/gemclean-heldout-scripts/gain.sh, cal.sh, avg.sh):
# gainload -> calibrate (XX, YY, corrected by GKB-net) -> average --factor 2.
# A second average from the same cal.ms (det/cal2.ms) tests determinism.
set -euo pipefail
. "$(dirname "$0")/env.sh"
mkdir -p "$R/work" "$R/det" "$R/logs"
cd "$R/scripts"
q(){ echo "quota $(date +%FT%T) $1: $(quota -s | awk 'NR==3{print $1} NR==4{print $1}' | tr '\n' ' ')"; }
step(){ name=$1; slots=$2; mem=$3; shift 3
  if [ -f "$R/logs/$name.done" ]; then echo "skip $name"; return; fi
  q "before $name"
  $LOCK --slots "$slots" --mem "$mem" -- $NICE /usr/bin/time -v -o "$R/logs/$name.time" "$@" > "$R/logs/$name.log" 2>&1
  touch "$R/logs/$name.done"
  grep -E "Elapsed|Maximum resident" "$R/logs/$name.time" | sed "s/^/$name /"
}
step gainload 1 6 $PY "$HELD" gainload "$R/gains" "$Z" "$R/work/gains.npz"
tail -1 "$R/logs/gainload.log"
step calibrate 1 8 $PY "$HELD" calibrate "$Z" "$R/work/gains.npz" "$R/work/cal.ms"
tail -1 "$R/logs/calibrate.log" | cut -c1-300
step average 1 6 $PY "$HELD" average "$R/work/cal.ms" "$R/cal2.ms" --factor 2
tail -1 "$R/logs/average.log" | cut -c1-300
step average-det 1 6 $PY "$HELD" average "$R/work/cal.ms" "$R/det/cal2.ms" --factor 2
q "after averages"
for d in "$R" "$R/det"; do
  (cd "$d" && find cal2.ms -type f | LC_ALL=C sort | xargs sha256sum) > "$d/cal2-rebuild.sha256"
done
python3 -I "$R/scripts/compare.py" "$R/scripts/cal2-workstation.sha256" "$R/scripts/cal2-nash.sha256" "$R/cal2-rebuild.sha256" "$R/det/cal2-rebuild.sha256" "$R/compare.json"
echo RUN-DONE
