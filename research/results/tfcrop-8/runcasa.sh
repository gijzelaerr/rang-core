#!/usr/bin/env bash
# usage: runcasa.sh BATCH  (from WSL)
set -euo pipefail
b=$1
bash /mnt/c/Users/gijsm/Worktrees/rang/tfcrop-8/tools/oracles/casa/tfcrop_probe.sh /mnt/d/rang/outputs/tfcrop-8-20261205/probes/$b ~/rang-scratch/tfcrop-8/$b job.json
rm -rf ~/rang-scratch/tfcrop-8/$b
