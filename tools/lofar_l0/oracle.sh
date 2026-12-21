#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# L0 oracle side (research/lofar-l0.md section 3): DP3 6.6.0 in
# rang-formats-oracle:20261030. Usage (WSL): oracle.sh <run_root> <stage>...
# <run_root>/in holds the originals (read-only), sky/ the sky models,
# work/ the prepared MSs, out/ H5parms, parsets, logs and /usr/bin/time output.
set -euo pipefail
R=$1; shift
IMG=rang-formats-oracle:20261030
mkdir -p "$R/work" "$R/out"
run() { # run <rw|ro> <command...>: one container, inputs read-only
  local wmode=$1; shift
  docker run --rm --network none -u "$(id -u):$(id -g)" \
    -e HOME=/tmp -e OMP_NUM_THREADS=2 --tmpfs /tmp \
    -v "$R/in:/in:ro" -v "$R/sky:/sky:ro" -v "$R/work:/work:$wmode" \
    -v "$R/scripts:/s:ro" -v "$R/out:/out" "$IMG" "$@"
}
dp3() { # dp3 <name> <parset lines...>; work/ read-only unless WORK_RW=1
  local name=$1; shift
  printf '%s\n' "$@" > "$R/out/$name.parset"
  local wmode=ro; [ "${WORK_RW:-0}" = 1 ] && wmode=rw
  if ! /usr/bin/time -v -o "$R/out/$name.time" \
      bash -c "$(declare -f run); R='$R' IMG='$IMG' run $wmode /opt/h5/bin/DP3.py /out/$name.parset" \
      > "$R/out/$name.log" 2>&1; then
    echo "FAILED $name"; tail -8 "$R/out/$name.log"; exit 1
  fi
  echo "ok $name $(grep -E 'Elapsed' "$R/out/$name.time" | awk '{print $NF}')"
}
list() { local d=$1 g=$2 s=""; for m in "$R"/in/$d/$g; do s="$s,/in/$d/$(basename "$m")"; done; echo "[${s#,}]"; }
prep() { # prep <set> <glob> <skymodel> [nocut]: one plain MS, the 300-lambda cut in FLAG
  local src=$1 glob=$2 sky=$3 set=$1 steps="steps=[uvw]"
  if [ "${4:-}" = nocut ]; then steps="steps=[]"; set=$src-nocut; fi
  rm -rf "$R/work/$set.MS"
  WORK_RW=1 dp3 "prep-$set-concat" "msin=$(list "$src" "$glob")" "msin.datacolumn=DATA" \
    "msout=/work/$set.MS" "msout.storagemanager=" "numthreads=2" \
    "$steps" "uvw.type=uvwflagger" "uvw.uvlambdamin=300"
  WORK_RW=1 dp3 "prep-$set-predict" "msin=/work/$set.MS" "msout=." "msout.datacolumn=MODEL_DATA" \
    "msout.storagemanager=" "numthreads=2" "steps=[predict]" "predict.type=predict" \
    "predict.sourcedb=/sky/$sky" "predict.usebeammodel=false"
}
solve() { # solve <set> <arm> <mode> <solint> <nchan> <extra ddecal keys...>
  local set=$1 arm=$2 mode=$3 solint=$4 nchan=$5; shift 5
  local name="solve-$set-$arm-$mode"
  rm -f "$R/out/$name.h5"
  dp3 "$name" "msin=/work/$set.MS" "msout=" "numthreads=2" "steps=[ddecal]" \
    "ddecal.type=ddecal" "ddecal.mode=$mode" "ddecal.modeldatacolumns=[MODEL_DATA]" \
    "ddecal.solint=$solint" "ddecal.nchan=$nchan" "ddecal.h5parm=/out/$name.h5" \
    "ddecal.flagunconverged=false" "ddecal.minvisratio=0" "$@"
}
TIGHT=("ddecal.tolerance=1e-9" "ddecal.maxiter=2000" "ddecal.detectstalling=false"
       "ddecal.stepsize=0.2" "ddecal.propagatesolutions=false")
for STAGE in "$@"; do
case $STAGE in
  prep-hba) prep hba 'L667520_SB0*_uv.MS' 3C295-sweijen.skymodel ;;
  prep-hba-nocut) prep hba 'L667520_SB0*_uv.MS' 3C295-sweijen.skymodel nocut ;;
  prep-lba) prep lba 'L812566_SB*_uv.MS' 3C196-SH-offringa.skymodel ;;
  solve-tight) # arms A, B, L
    for mode in diagonal diagonalphase scalarphase; do
      solve hba A $mode 1 16 "${TIGHT[@]}" "ddecal.uvlambdamin=0"
      solve hba B $mode 12 16 "${TIGHT[@]}" "ddecal.uvlambdamin=0"
      solve lba L $mode 1 8 "${TIGHT[@]}" "ddecal.uvlambdamin=0"
    done ;;
  solve-side) # arm D (DP3 defaults), arm C (LINC values), cut cross-check X
    for mode in diagonal diagonalphase scalarphase; do
      solve hba D $mode 1 16 "ddecal.propagatesolutions=false" "ddecal.uvlambdamin=0"
      solve hba C $mode 1 1 "ddecal.tolerance=1e-3" "ddecal.maxiter=50" "ddecal.stepsize=0.2" \
        "ddecal.propagatesolutions=true" "ddecal.uvlambdamin=0"
    done
    solve hba-nocut X diagonal 1 16 "${TIGHT[@]}" "ddecal.uvlambdamin=300" ;;
  dump) # read-probe references (python-casacore)
    for ms in /work/hba.MS /work/lba.MS /in/lba/L812566_SB080_uv.MS; do
      n=$(basename "$ms" .MS)
      run ro bash -c "cd /tmp && /opt/h5/bin/python -I /s/dump_cols.py $ms /out/dump-$n.npz"
    done ;;
  apply) # format check: DP3 applycal of snelkat's arm A diagonal H5parm on a copy
    rm -rf "$R/work/hba-apply.MS"; cp -r "$R/work/hba.MS" "$R/work/hba-apply.MS"
    WORK_RW=1 dp3 apply-hba-A-diagonal "msin=/work/hba-apply.MS" "msout=." \
      "msout.datacolumn=CORRECTED_DATA" "msout.storagemanager=" "numthreads=2" "steps=[ac]" \
      "ac.type=applycal" "ac.parmdb=/out/rang-hba-A-diagonal.h5" "ac.steps=[amp,ph]" \
      "ac.amp.correction=amplitude000" "ac.ph.correction=phase000"
    run ro bash -c "cd /tmp && /opt/h5/bin/python -I /s/dump_cols.py /work/hba-apply.MS /out/apply-hba-A-diagonal.npz CORRECTED_DATA FLAG" ;;
  *) echo "unknown stage $STAGE"; exit 2 ;;
esac
done
