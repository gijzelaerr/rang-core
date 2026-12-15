#!/bin/bash
# R3 after amendment 6: fetch pass 3 (records the lost list), pass 4 at least an hour later
# (writes fetch.done when the list is identical), then conversion. Each pass must find
# exactly amendment 6's 202 chunks (fetch-pass1.json's list) and no failure.
set -u
R=$HOME/rang-data/outputs/20261214-caracal-compare-R3
cd $R
REC=mvf/1752217944-receipts
log() { echo "$(date -Is) $*" >> logs/chain.log; }
same() {
  python3 - "$REC/fetch-pass1.json" "$REC/fetch.json" <<'EOF'
import json, sys
a, b = (json.load(open(p)) for p in sys.argv[1:])
ok = sorted(a["lost"]) == sorted(b["lost"]) and not b["failed"] and len(b["lost"]) == 202
print("lost list identical to amendment 6:", ok)
sys.exit(0 if ok else 1)
EOF
}
for p in 3 4; do
  [ $p = 4 ] && { log "waiting 3,700 s for pass 4"; sleep 3700; }
  bash fetch.sh
  cp -p $REC/fetch.json $REC/fetch-pass$p.json; cp -p logs/fetch.log logs/fetch-pass$p.log; cp -p logs/fetch.time logs/fetch-pass$p.time
  same >> logs/chain.log 2>&1 || { log "pass $p: lost list differs or a chunk failed; stop"; exit 1; }
done
[ -e $REC/fetch.done ] || { log "no fetch.done after pass 4; stop"; exit 1; }
q=$(quota -s -w 2>/dev/null | awk '/\/dev\//{print $2}' | tr -d G)
log "quota used ${q} G before convert"
[ -n "$q" ] && [ "$q" -lt 9500 ] || { log "quota ${q} G: not under 9,500 G with ~230 G to write; stop"; exit 1; }
log "convert start"
SCANS=1,3,5,9,13,17,19,21,23,25,27,29,31,33,35,39,43,48,50 bash scripts/uhfs_convert.sh 1752217944 > logs/convert.log 2>&1
log "convert end rc=$?"
