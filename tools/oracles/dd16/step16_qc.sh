#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# DD16 arm O, step 2: QuartiCal 0.2.7's DD diag_complex solve on MODEL_D0..
# (section 4: 4 x 8 s, one frequency interval, nothing pinned, ITERS its cap),
# single-threaded as DD4c. Usage: step16_qc.sh SCRATCH DIR NDIR ITERS
source "$(dirname "$0")/common16.sh"
s=$1; d=$2; n=$3; iters=$4; log="$d/qc.log"; : > "$log"
recipe=""
for f in $(seq 0 $((n - 1))); do recipe="${recipe:+$recipe:}MODEL_D$f"; done
rm -rf "$s/gains" "$s/qclogs"
( cd "$s" && OMP_NUM_THREADS=1 NUMBA_NUM_THREADS=1 /usr/bin/time -f "%e %M %x" -o "$d/qc-time.txt" \
  "$venv/bin/goquartical" \
    input_ms.path="$s/sub.ms" input_ms.data_column=DATA input_ms.weight_column=WEIGHT_SPECTRUM \
    input_ms.time_chunk=0 input_ms.freq_chunk=0 input_model.recipe="$recipe" \
    solver.terms="[G]" solver.iter_recipe="[$iters]" solver.convergence_criteria=1e-7 \
    solver.convergence_fraction=0.99 solver.reference_antenna=0 solver.robust=false \
    solver.threads=1 mad_flags.enable=false output.flags=false output.overwrite=true \
    output.gain_directory="$s/gains" output.log_directory="$s/qclogs" \
    dask.threads=1 dask.scheduler=single-threaded \
    G.type=diag_complex G.direction_dependent=true G.pinned_directions="[]" \
    G.time_interval=4 G.freq_interval=0 >> "$log" 2>&1 )
rm -rf "$d/gains"; cp -r "$s/gains" "$d/gains"
