#!/usr/bin/env bash
# native-oracles: rang-core selfcal (#65 arm R, rang-smoke.yaml) from the baseline
# and the native wheel on #65's smoke, order baseline, native, native, baseline,
# one shared hold of 16 slots, not pinned. Each run on a fresh arm copy.
set -euo pipefail
H=/home/gijs/Worktrees/rang/native-oracles/research/results/selfcal-caracal-65
R=/home/gijs/rang-data/outputs/20261207-native-oracles
O=/home/gijs/rang-data/oracles/rang-nash
one() {  # kind tag
  local k=$1 run=$R/rang/$2
  rm -rf "$run"; mkdir -p "$run"
  "$O/venv-baseline/bin/python" "$H/prep.py" arm "$R/smoke-base.ms" "$run/run.ms" > "$run/prep.out"
  { echo "wheel=$k"; sha256sum "$O"/wheel-$k/dist/*.whl; date --iso-8601=seconds; uptime; } > "$run/provenance.txt"
  python3 "$H/measure.py" "$run/measure.json" -- "$H/rang_arm.sh" "$O/venv-$k" "$H/rang-smoke.yaml" "$run/run.ms" "$run/out" \
    || echo "rc=$?" >> "$run/provenance.txt"
  ( cd "$run/run.ms" && find . -type f | sort | xargs sha256sum ) > "$run/ms-sha256.txt"
  rm -rf "$run/run.ms"
  echo "$2 $(python3 -c "import json;m=json.load(open('$run/measure.json'));print(m.get('wall_s'),m.get('peak_rss_gb'),m.get('exit_code'),m.get('cpu_s'),m.get('neighbour_cores_mean'))")"
}
one baseline r1-baseline; one native r1-native; one native r2-native; one baseline r2-baseline
echo CHAIN-DONE
