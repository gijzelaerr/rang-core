# SPDX-License-Identifier: MIT
# caracal-compare-430: shared settings of k.sh, q.sh, r.sh and post.sh (sourced).
# Paths are nash's (research/native-oracles.md, research/nash-host.md). Override by
# exporting the variable first.
H=${H:-$(dirname "$(realpath "${BASH_SOURCE[0]}")")}
S65=$H/../selfcal-caracal-65
F65=$H/../flux-gap-65
CO=$H/../cubical-oracle
CARACAL=${CARACAL:-$HOME/rang-data/oracles/caracal-1.2.2}
CARACAL_IMAGES=${CARACAL_IMAGES:-$CARACAL/images}
OI=$HOME/rang-data/oracle-images
CASA=${CASA:-$OI/rang-o-casa_6.7.6.14.sif}
FMT=${FMT:-$OI/rang-formats-oracle_20261030.sif}
TIME_BIN=${TIME_BIN:-/usr/bin/time}
PY=${PY:-$HOME/rang-data/oracles/rang-nash/venv-baseline/bin/python}
BPY=${BPY:-$PY}   # post.sh: PyBDSF 1.14.1 fails under numpy 2.5; a venv as flux-gap-65/build.sh makes
RANG_VENV=${RANG_VENV:-}   # r.sh: the venv with the rang wheel under test (BUILD_COMMIT inside)
export OMP_NUM_THREADS=16 OPENBLAS_NUM_THREADS=16 MKL_NUM_THREADS=16 NUMBA_NUM_THREADS=16 RAYON_NUM_THREADS=16
row() { "$PY" "$H/row.py" "$@"; }
# step NAME CMD...: run once (rc 0 in steps.tsv skips it), log, /usr/bin/time -v.
# CMD may be a function of these scripts (they are exported).
step() {
  local name=$1; shift
  grep -q "^$name	.*	0$" "$steps" 2>/dev/null && return 0
  local t0 rc=0; t0=$(date +%s.%N)
  "$TIME_BIN" -v -o "$out/$name.time" bash -c '"$@"' _ "$@" > "$out/$name.log" 2>&1 || rc=$?
  printf '%s\t%s\t%s\t%s\n' "$name" "$t0" "$(date +%s.%N)" "$rc" >> "$steps"
  return $rc
}
# casa DIR CODE: CASA 6.7.6's python in the oracle image, DIR bound at the same path.
casa() {
  apptainer exec --containall --env HOME=/tmp --pwd /tmp --bind "$1:$1" "$CASA" \
    /opt/casa/bin/python -I -c "$2"
}
export -f row casa
export H PY BPY CASA
