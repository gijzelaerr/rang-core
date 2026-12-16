#!/usr/bin/env bash
# #383 section 8 on nash: build the diag wheel (h3/diag-cycles.diff on
# h3-383), then ESO 137-006 M0 with RANG_DIAG_CYCLES for seeds 0, 1, 5 at
# -auto-threshold 1 (c1) and 3 (c3), every clean its own shared heavy_lock
# hold, then cyc383.py: a smoke pre-check (seed 0, -nmiter 2, control (b)),
# logs/DONE-c1 after the 1σ arm's analysis, logs/DONE at the end. $W must
# hold the branch with diag-cycles.diff applied; cyc383.py is copied to $R.
set -u
source ~/.rang-env.sh
W=/home/gijs/Worktrees/rang/h3-383
R=/home/gijs/rang-data/outputs/20261216-h3-383
L="python3 /home/gijs/Github/rang/tools/heavy_lock.py"
cd $R
mkdir -p logs c1 c3 smoke
grep -q RANG_DIAG_CYCLES $W/core/src/gemclean/multiscale.rs || { echo "hook missing" > logs/DONE; exit 1; }
quota -s > logs/quota-start.txt 2>&1
s=$(date +%s)
$L run --slots 8 --mem 16 -- nice -n 19 ionice -c3 bash -c "
  set -e; export CARGO_BUILD_JOBS=8 UV_INDEX_URL=https://pypi.org/simple
  cd $W && python3 tools/wheel/build.py $R/wheel
  uv venv -q -p 3.12 $R/venv
  uv pip install -q -p $R/venv/bin/python $R/wheel/dist/*.whl python-casacore numpy astropy scipy
  $R/venv/bin/python -c 'import rang, rang._core; print(rang.__version__)'
" > logs/build.log 2>&1
echo "exit $? wall $(( $(date +%s)-s ))" > logs/build.done
grep -q "^exit 0" logs/build.done || { date -Is > logs/DONE; exit 1; }
[ -d eso137-lband-B.ms ] || cp -al /home/gijs/rang-data/outputs/dev-img-eso-src/eso137-lband-B.ms eso137-lband-B.ms
touch logs/ms.stamp
ARGS="-no-update-model-required -size 4800 4800 -scale 1.5asec -weight briggs -0.5 -niter 3000000 -mgain 0.8 -nmiter 25 \
 -wgridder-accuracy 0.0001 -channels-out 6 -join-channels \
 -fit-spectral-pol 3 -auto-mask 4.0 -multiscale -data-column CORRECTED_DATA -field 1 -scans 9,10,11 \
 -unit-weights -memory-limit 31"
one() { # arm seed auto-threshold [extra args]
  local d=$1 n=$2 at=$3; shift 3
  local pert=""; [ "$n" != 0 ] && pert="RANG_GEMCLEAN_PERTURB=$n,7.6e-07"
  mkdir -p $R/$d/run-$n.cyc
  local t0=$(date +%s)
  $L run --slots 8 --mem 28 -- env $pert RANG_DIAG_CYCLES=$R/$d/run-$n.cyc nice -n 19 ionice -c3 \
    /usr/bin/time -v -o $d/run-$n.time \
    $R/venv/bin/python -m rang.gemclean -name $R/$d/run-$n -j 8 $ARGS -auto-threshold $at "$@" $R/eso137-lband-B.ms \
    > $d/run-$n.log 2>&1
  echo "exit $? wall $(( $(date +%s)-t0 )) $(date -Is)" > $d/run-$n.done
}
one smoke 0 1.0 -nmiter 2
$L run --slots 2 --mem 8 -- nice -n 19 ionice -c3 $R/venv/bin/python $R/cyc383.py $R $R/smoke.json smoke > logs/smoke.log 2>&1
$R/venv/bin/python - <<'PY' > logs/smoke.verdict 2>&1
import json
c = json.load(open("/home/gijs/rang-data/outputs/20261216-h3-383/smoke.json"))["controls"]
ok = c["smoke"]["model_rel"] < 1e-6 and c["smoke"]["residual_rel"] < 1e-6 and min(c["restore_sign_max_abs_sigma"].values()) < 0.01
print("PASS" if ok else "FAIL", json.dumps(c["smoke"]), c["restore_sign_max_abs_sigma"], c["orientation"]["chosen"])
PY
grep -q '^PASS' logs/smoke.verdict || { date -Is > logs/DONE; exit 1; }
p1=(); p3=()
for n in 0 1 5; do one c1 $n 1.0 & p1+=($!); sleep 5; done
for n in 0 1 5; do one c3 $n 3.0 & p3+=($!); sleep 5; done
wait "${p1[@]}"
an() { # arms tag
  local t0=$(date +%s)
  $L run --slots 2 --mem 16 -- nice -n 19 ionice -c3 $R/venv/bin/python $R/cyc383.py $R $R/cyc-$2.json $1 > logs/cyc-$2.log 2>&1
  echo "exit $? wall $(( $(date +%s)-t0 ))" > logs/cyc-$2.done
}
an c1 c1
date -Is > logs/DONE-c1
wait "${p3[@]}"
find eso137-lband-B.ms -type f -newer logs/ms.stamp > logs/ms-newer.txt
an c1,c3 all
quota -s > logs/quota-end.txt 2>&1
date -Is > logs/DONE
