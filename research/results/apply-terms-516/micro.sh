#!/bin/bash
# SPDX-License-Identifier: MIT
# apply-terms-516: #476's kernel bench (b476.py) on nash, main and branch
# interleaved, 3 invocations x 3 runs per arm and shape, each invocation its
# own shared 4-slot hold (nash.sh micro), RAYON_NUM_THREADS=4.
cd /home/gijs/rang-data/outputs/20261214-apply-terms-516 || exit 1
for r in 1 2 3; do
  for shape in "4 4096 0 gt" "4 4096 0 full" "64 64 2016 full" "64 64 2016 gt"; do
    for arm in main branch; do
      # shellcheck disable=SC2086
      echo "$arm $r $(./nash.sh micro $arm $shape 3 | tail -1)"
    done
  done
done
echo "MICRO DONE $(date -Is)"
