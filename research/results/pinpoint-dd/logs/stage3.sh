W=C:/Users/gijsm/Worktrees/rang/pinpoint-dd; R=D:/rang/outputs/20261205-pinpoint-dd; PY=$W/.venv/Scripts/python.exe
export RAYON_NUM_THREADS=8
cd $W
step() { local t=$(date +%s); $PY tools/oracles/pinpoint_dd/ppdd.py "$@" > $R/logs/$(echo "$*" | cut -d' ' -f1,3 | tr ' ' '-').log 2>&1; local rc=$?; echo "$* rc=$rc $(( $(date +%s)-t )) s"; return $rc; }
step k3a $R || { echo "K3a failed: stop"; exit 3; }
step model $R || exit 4
step oracle $R O-C || exit 5
( step oracle $R O-P ) > $R/logs/op.out 2>&1 &
OP=$!
for a in C P Pc Pcs Ps Pk; do step arm $R $a; done
wait $OP; cat $R/logs/op.out
step score $R
if $PY -c "import json,sys; r=json.load(open('$R/score.json'))['readings']; sys.exit(0 if r.get('Pc_vs_C',{}).get('reading')=='better' else 1)"; then
  echo "Pc better than C: O-Pc runs (A3)"; step oracle $R O-Pc; step score $R
else echo "Pc not better than C: O-Pc not run (A3)"; fi
