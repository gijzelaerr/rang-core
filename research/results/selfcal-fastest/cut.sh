#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# selfcal-fastest (research/selfcal-fastest.md): #65's arm R on its cut, both
# rounds (#65's rang-cut.yaml), main then branch, each in its own shared
# 16-slot hold pinned as #65 (cores 20-35, nice 19, ionice -c3), under
# profile.py's timers. #65's base.ms is read only; each arm gets a fresh copy
# with B flagged. Afterwards the selfcal outputs (no JSON, no logs) and every
# file of the MS are hashed (SHA-256) for the identity check.
# Usage: cut.sh   (venvs in B; ARMS="main branch" by default)
set -uo pipefail
H=$(dirname "$(realpath "$0")")
R=$HOME/rang-data/outputs/20261207-selfcal-fastest/cut
B=$HOME/Build/tmp/20261207-selfcal-fastest
cfg=$H/../selfcal-caracal-65/rang-cut.yaml
for arm in ${ARMS:-main branch}; do
  run=$R/$arm
  [ -f "$run/ms.sha" ] && continue
  bash "$H/profile-cut.sh" "$B/venv-$arm" "cut/$arm" "$cfg"
  (cd "$run/run/selfcal" && find . -type f ! -name '*.json' ! -name '*.log' | sort | xargs sha256sum) > "$run/selfcal.sha"
  (cd "$run/run.ms" && find . -type f ! -name table.lock | sort | xargs sha256sum) > "$run/ms.sha"
done
echo "$(date --iso-8601=seconds) cut done"
