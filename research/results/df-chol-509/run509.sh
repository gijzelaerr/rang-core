# Interleaved Df timings (cut) of frozen copies of the extension:
# 3 invocations x 3 runs per arm, then the outputs of every arm against
# the first (cmp485.py: #485's tolerance check; here every line must say
# bit-equal 1.0000).
#   S=<scratch dir> PY=<python> bash run509.sh NT NCH name=path/_core.pyd ...
export RAYON_NUM_THREADS=4
S=${S:?set S to a scratch directory}
PY=${PY:?set PY to a python with numpy}
HERE=$(cd "$(dirname "$0")" && pwd)
NT=$1; NCH=$2; shift 2
for r in 1 2 3; do
  for arm in "$@"; do
    name=${arm%%=*}; pyd=${arm#*=}
    printf '%-8s' "$name"; $PY $HERE/b509.py $pyd $NT $NCH 3 $S/${name}_${NT}_${NCH}
  done
done
first=${1%%=*}; shift
for arm in "$@"; do
  name=${arm%%=*}
  echo "== $name against $first"
  $PY $HERE/../df-solve-485/cmp485.py $S/${first}_${NT}_${NCH}.npz $S/${name}_${NT}_${NCH}.npz
done
