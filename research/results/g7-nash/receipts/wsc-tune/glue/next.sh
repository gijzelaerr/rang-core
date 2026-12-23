#!/usr/bin/env bash
set -u
cd /home/gijs/rang-data/outputs/20261222-g7-wsc-tune
bash /home/gijs/rang-data/outputs/20261222-g7-wsc-tune/scripts/g7-nash/wsc-tune/combo.sh >> /home/gijs/rang-data/outputs/20261222-g7-wsc-tune/combo.log 2>&1
bash /home/gijs/rang-data/outputs/20261222-g7-wsc-tune/scripts/g7-nash/wsc-tune/score.sh screen /home/gijs/rang-data/outputs/20261222-g7-wsc-tune/T4/runs/WN-j16-r1 /home/gijs/rang-data/outputs/20261222-g7-wsc-tune/T4/runs/WM-j16-r1 >> /home/gijs/rang-data/outputs/20261222-g7-wsc-tune/score-screen.log 2>&1 || { echo SCORE-FAILED; exit 1; }
python3 - <<PY || { echo "T4 FAILS IMAGE RULE"; exit 1; }
import json,sys
p=json.load(open("/home/gijs/rang-data/outputs/20261222-g7-wsc-tune/scores-screen/compare.json"))["pairs"]
ok=all(p[k]["restored_rms_over_sigma"]<=0.1 and p[k]["restored_largest_jy"]<=0.003 for k in ("GD-WN","GC-WM"))
print("T4 image rule", ok); sys.exit(0 if ok else 1)
PY
echo @shm > /home/gijs/rang-data/outputs/20261222-g7-wsc-tune/win-WM.flags; echo @shm > /home/gijs/rang-data/outputs/20261222-g7-wsc-tune/win-WN.flags
bash /home/gijs/rang-data/outputs/20261222-g7-wsc-tune/scripts/g7-nash/wsc-tune/rounds.sh >> /home/gijs/rang-data/outputs/20261222-g7-wsc-tune/rounds.log 2>&1 || { echo ROUNDS-FAILED; exit 1; }
bash /home/gijs/rang-data/outputs/20261222-g7-wsc-tune/scripts/g7-nash/wsc-tune/score.sh rounds /home/gijs/rang-data/outputs/20261222-g7-wsc-tune/win/runs/WN-j16-r1 /home/gijs/rang-data/outputs/20261222-g7-wsc-tune/win/runs/WM-j16-r1 >> /home/gijs/rang-data/outputs/20261222-g7-wsc-tune/score-rounds.log 2>&1 || { echo SCORE2-FAILED; exit 1; }
echo NEXT-DONE
