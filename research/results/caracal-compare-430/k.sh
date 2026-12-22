#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# caracal-compare-430 arm K: CARACal 1.2.2 as shipped (research/caracal-compare-430.md 2).
# Usage: k.sh ROW RUN_ROOT      (inside a heavy_lock hold; RUN_ROOT/K is written)
# Full rows run CARACal in four phases with the shipped workers in their order; the
# phases only add the snapshots the other arms need:
#   A  getdata .. flag            (calibrators split, prep, flag)
#   B  crosscal .. inspect        (CLEARCAL=1 first: CASA clearcal(addmodel=True) over
#                                  every field, the UHF gate D r3 fix, uhf-gate.md)
#   C  transform__2 .. flag__2    then target-flagged.ms := the flagged target (Q and R
#                                  start from it) and B channels flagged in K's own copy
#   D  selfcal
# R0 and S0 run C's flag__2 and D on the split-shaped #65 cut (fixms.sh: the shaping
# of native-oracles.md 8, run on the copy before phase C).
set -euo pipefail
source "$(dirname "$(realpath "$0")")/common.sh"
r=$1; root=$(realpath -m "$2"); run=$root/K; out=$run/out; steps=$out/steps.tsv
mkdir -p "$out" "$run/msdir"
kind=$(row "$r" kind); src=$(row "$r" source_ms); target=$(row "$r" fields.target)
id=$(basename "$src" .ms)
shipped=$("$CARACAL/venv/bin/python" -c "import caracal,os;print(os.path.join(os.path.dirname(caracal.__file__),'sample_configurations','meerkat-continuum-defaults.yml'))")
"$PY" "$H/kconfig.py" "$shipped" "$H/rows.json" "$r" "$run/run.yml" --dataid "$id" > "$out/kconfig.json"
sha256sum "$shipped" "$run/run.yml" > "$out/config.sha256"
cc() { ( cd "$run" && "$CARACAL/venv/bin/caracal" -b -nr -c "$run/run.yml" -ct singularity -sid "$CARACAL_IMAGES" "$@" ); }
export -f cc; export run CARACAL CARACAL_IMAGES
corr=$run/msdir/$id-$target-corr.ms
if [ "$kind" = full ]; then
  [ -d "$run/msdir/$id.ms" ] || step stage cp -a "$src" "$run/msdir/$id.ms"
  step phase-A cc -ew flag
  if [ "${CLEARCAL:-0}" = 1 ]; then
    step clearcal casa "$run" "from casatasks import clearcal; clearcal(vis='$run/msdir/$id-cal.ms', addmodel=True)"
  fi
  step phase-B cc -sw crosscal -ew inspect
  step phase-C cc -sw transform__2 -ew flag__2
else
  [ -d "$corr" ] || step stage cp -a "$src" "$corr"
  step shape "$H/fixms.sh" "$corr" "$target" "$id"
  step phase-C cc -sw flag__2 -ew flag__2
fi
[ -d "$run/target-flagged.ms" ] || step snapshot cp -a "$corr" "$run/target-flagged.ms"
step heldout "$PY" "$H/heldout.py" "$corr"
[ "${K_PREP:-0}" = 1 ] && exit 0   # amendment 15: phase D is timed by a second call
step phase-D cc -sw selfcal -ew selfcal
echo "K done: $(date --iso-8601=seconds)" >> "$out/done.txt"
