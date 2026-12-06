#!/bin/bash
# SPDX-License-Identifier: MIT
# One selfcal-strategy arm on nash (research/selfcal-strategy.md section 7):
#   RANG_HEAVY_SLOTS=60 RANG_HEAVY_MEM_GB=400 python3 ~/Github/rang/tools/heavy_lock.py \
#     run --slots 6 --mem 32 -- nice -n 19 ionice -c3 arm.sh ARM
# Runs `rang-core run` of arm-ARM.yaml on ARM's own copy of the cut, with the
# build's venv, after recording the provenance and the configuration check.
set -euo pipefail
arm=$1
root=$HOME/rang-data/outputs/20261130-selfcal-strategy
build=$HOME/Build/tmp/20261130-selfcal-strategy
tree=$HOME/Worktrees/rang/selfcal-strategy
venv=$build/venv-run
until [ -f "$build/venv-run.ready" ]; do sleep 20; done
cd "$root/$arm"
cp "$tree/research/results/selfcal-strategy/arm-$arm.yaml" cfg.yaml
{
  echo "arm $arm host $(hostname) start $(date -Is)"
  echo "tree $(git -C "$tree" rev-parse HEAD)"
  cat "$build/wheel/source-commit.txt" 2>/dev/null || true
  sha256sum "$build"/wheel/dist/*.whl cfg.yaml
  env | grep -E '^(RANG_|RAYON|OMP)' | sort
} > provenance.txt
"$venv/bin/rang-core" config check cfg.yaml cut.ms > config-check.txt 2>&1
/usr/bin/time -v -o time-run.txt "$venv/bin/rang-core" run cfg.yaml cut.ms > run.out 2>&1
echo "end $(date -Is)" >> provenance.txt
