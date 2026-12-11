#!/bin/bash
# SPDX-License-Identifier: MIT
# issue #489: dev-smoke field 3 Stokes I -no-reorder with -memory-report, main vs branch, 2 interleaved
# runs; the read phase's peak heap from g-report.json. Run under the heavy lock after run.sh.
set -u
R=/home/gijs/rang-data/outputs/20261211-gemclean-floor-489
MS=$R/dev-smoke.ms
log=$R/memrep.log
COMMON=(-size 1536 1536 -scale 6asec -weight briggs -0.3 -niter 2000 -mgain 0.9 -auto-threshold 3
        -channels-out 2 -join-channels -data-column DATA -no-update-model-required -j 8 -field 3
        -pol I -no-reorder -memory-report)
for rep in 1 2; do
for arm in main branch; do
  out=$R/memrep/$arm-$rep; mkdir -p "$out/tmp"
  "$R/target-$arm/release/gemclean" -name "$out/img" "${COMMON[@]}" -temp-dir "$out/tmp" "$MS" > "$out/gemclean.log" 2>&1; rc=$?
  ph=$(python3 - "$out/img-report.json" <<'EOF'
import json, sys
r = json.load(open(sys.argv[1]))
def walk(o):
    if isinstance(o, dict):
        if 'label' in o and 'heap_peak_bytes' in o:
            yield o
        for v in o.values():
            yield from walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from walk(v)
ps = list(walk(r))
top = max(ps, key=lambda p: int(p['heap_peak_bytes'])) if ps else None
read = [p for p in ps if 'read' in p['label'].lower()]
print(' '.join(f"[{p['label']}] peak={p['heap_peak_bytes']}" for p in read),
      f"| run peak [{top['label']}]={top['heap_peak_bytes']}" if top else '| no phases',
      f"| read s={r.get('seconds', {}).get('read')}")
EOF
)
  echo "memrep $arm-$rep rc=$rc $ph" >> $log
done
done
echo DONE >> $log
