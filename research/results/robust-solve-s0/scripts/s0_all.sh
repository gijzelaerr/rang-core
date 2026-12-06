#!/usr/bin/env bash
# The sim harness, then (only if checks a-c pass, section 6) the LUNO sets.
set -euo pipefail
O=/mnt/c/Users/gijsm/Worktrees/rang/robust-solve-s0/outputs
RUN=$HOME/Build/tmp/20261205-robust-solve-s0
bash $O/s0_sim.sh
$HOME/Github/rang/.venv/bin/python - "$RUN/score-sim.json" <<'PY'
import json, sys
h = json.load(open(sys.argv[1]))["sim"]["harness"]
print("harness", json.dumps(h))
sys.exit(0 if h.get("a_pass") and h.get("b_pass") and h.get("c_pass") else 3)
PY
bash $O/s0_luno.sh 1830
bash $O/s0_luno.sh 1934
echo LUNO_DONE
