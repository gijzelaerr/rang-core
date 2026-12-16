#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# #551 cut: arm.sh SEED ARM (A|B|C). Copies the seed's MS, runs selfcal.
set -euo pipefail
seed=$1 arm=$2
case $arm in
  A) masks="cleanmask_method: [wsclean]
  cleanmask_thr: [5, 4]";;
  B) masks="cleanmask_method: [wsclean, breizorro]
  cleanmask_thr: [5, 6.5]";;
  C) masks="cleanmask_method: [wsclean, breizorro]
  cleanmask_thr: [5, 6.5]
  cleanmask_shallow: [4]";;
esac
d=out/s$seed-$arm; rm -rf "$d"; mkdir -p "$d"
cp -r s$seed.ms "$d/x.ms"
cat > "$d/config.yaml" <<YAML
version: 1
fields: {target: [GEMCLEAN_BENCH]}
image:
  gemclean: ${GEM:-/home/user/551-target/release/gemclean}
  size: 1024
  scale: 1.5asec
  weight: briggs
  robust: 0
  mgain: 0.9
  multiscale: true
  niter: 1000000
selfcal:
  rounds: 3
  terms: [{type: Sp, solint: 15}]
  refant: M000
  input_column: DATA
  clean_cutoff: [3, 2, 1.5, 1]
  $masks
YAML
SECONDS=0
PYTHONPATH=/home/user/wt/551/python /home/user/venv/bin/python -c "import sys; from rang import core_cli; core_cli.dispatch(sys.argv[1:])" selfcal "$d/config.yaml" "$d/x.ms" > "$d/log.txt" 2>&1
echo "$SECONDS" > "$d/seconds"; echo "s$seed $arm ${SECONDS}s"
