#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Issue #78 phase 1: the read counts on main, field cache on and off.
# Writes PHASE1.DONE when finished; progress in phase1.log.
set -uo pipefail
R=$HOME/rang-data/outputs/20261210-cal-read-once
cd "$R"
L=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 8 --mem 12 -- nice -n 19 ionice -c3)
[ -e "$R/venv-main" ] || ./arms.sh venv main
"${L[@]}" ./counts.sh dev-smoke main on
"${L[@]}" ./counts.sh dev-smoke main off count-dev-smoke-main-on
"${L[@]}" ./counts.sh dev-cal main on
"${L[@]}" ./counts.sh dev-cal main off count-dev-cal-main-on
date -Is > "$R/PHASE1.DONE"
