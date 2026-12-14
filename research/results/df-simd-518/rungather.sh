# Interleaved Df timings of the gather prototype: one extension, arms are
# tile widths (DF518_TILE; 0 = no gather). 3 invocations x 3 runs per arm.
#   S=<scratch> PY=<python> B=<b509.py> bash rungather.sh PYD "0 2 4 8 16"
export RAYON_NUM_THREADS=4
PYD=$1; ARMS=$2
for c in "1 4096" "4 1024" "16 256"; do
  set -- $c
  for r in 1 2 3; do
    for t in $ARMS; do
      printf 'tile%-4s' "$t"; DF518_TILE=$t $PY $B $PYD $1 $2 3 $S/tile${t}_$1_$2
    done
  done
done
