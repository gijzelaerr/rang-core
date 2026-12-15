#!/bin/bash
# SPDX-License-Identifier: MIT
# The #528 gate's cases, in order: the binary fit cases on the branch, then every
# extension case on both arms (section 3's F and V cases and F1j16), then the
# direct refusal read F1j16-lim8 (F1 at 16 threads with -memory-limit 8).
S=/c/Users/gijsm/Worktrees/rang/psf-mem-528/research/results/gemclean-mem-528/scripts/run.sh
O=/d/rang/outputs/20261215-psf-mem-528
H=$O/H/pilot.ms; B=$O/base/pilot.ms
run() { bash $S image "$@"; }
run after F1-bin $H 4096 1e-6 bin 8 -memory-limit 1000
run after F2-bin $H 2048 1e-6 bin 8 -memory-limit 1000
run after F3-bin $H 4096 1e-4 bin 8 -memory-limit 1000
run after F4-bin $H 2048 1e-4 bin 8 -memory-limit 1000
for arm in after before; do
  run $arm F1 $H 4096 1e-6 ext 8 -memory-limit 1000
  run $arm F2 $H 2048 1e-6 ext 8 -memory-limit 1000
  run $arm F3 $H 4096 1e-4 ext 8 -memory-limit 1000
  run $arm F4 $H 2048 1e-4 ext 8 -memory-limit 1000
  run $arm V1 $B 4096 1e-6 ext 8 -memory-limit 1000
  run $arm V2 $B 2048 1e-6 ext 8 -memory-limit 1000
  run $arm V3 $H 3072 1e-6 ext 8 -memory-limit 1000
  run $arm V4 $B 4096 1e-4 ext 8 -memory-limit 1000
  run $arm V5 $H 3072 1e-4 ext 8 -memory-limit 1000
  run $arm F1j16 $H 4096 1e-6 ext 16 -memory-limit 1000
  run $arm F1j16-lim8 $H 4096 1e-6 ext 16 -memory-limit 8
done
echo cases done
