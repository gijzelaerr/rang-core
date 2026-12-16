#!/usr/bin/env bash
# #383 section 7 on nash: build the diag wheel (diag.diff on diag-383), then
# D1 (RANG_DIAG_PICKS, seeds 0, 1, 5 and seed 0 at -j 4) and D2 (seeds 0-8
# with -multiscale-max-scales 6), every clean its own shared heavy_lock hold.
set -u
source ~/.rang-env.sh
W=/home/gijs/Worktrees/rang/diag-383
R=/home/gijs/rang-data/outputs/20261216-diag-383
L="python3 /home/gijs/Github/rang/tools/heavy_lock.py"
cd $R
mkdir -p logs d1 d2
s=$(date +%s)
$L run --slots 8 --mem 16 -- nice -n 19 ionice -c3 bash -c "
  set -e; export CARGO_BUILD_JOBS=8 UV_INDEX_URL=https://pypi.org/simple
  cd $W && python3 tools/wheel/build.py $R/wheel
  uv venv -q -p 3.12 $R/venv
  uv pip install -q -p $R/venv/bin/python $R/wheel/dist/*.whl python-casacore numpy astropy scipy
  $R/venv/bin/python -c 'import rang, rang._core, rang.stability; print(rang.__version__)'
" > logs/build.log 2>&1
echo "exit $? wall $(( $(date +%s)-s ))" > logs/build.done
grep -q "^exit 0" logs/build.done || exit 1
[ -d eso137-lband-B.ms ] || cp -al /home/gijs/rang-data/outputs/dev-img-eso-src/eso137-lband-B.ms eso137-lband-B.ms
touch logs/ms.stamp
ARGS="-no-update-model-required -size 4800 4800 -scale 1.5asec -weight briggs -0.5 -niter 3000000 -mgain 0.8 -nmiter 25 \
 -auto-threshold 1.0 -wgridder-accuracy 0.0001 -channels-out 6 -join-channels \
 -fit-spectral-pol 3 -auto-mask 4.0 -multiscale -data-column CORRECTED_DATA -field 1 -scans 9,10,11 \
 -unit-weights -memory-limit 31"
one() { # dir seed slots extra-env extra-args...
  local d=$1 n=$2 j=$3 tag=$4 envx=$5; shift 5
  local pert=""; [ "$n" != 0 ] && pert="RANG_GEMCLEAN_PERTURB=$n,7.6e-07"
  local t0=$(date +%s)
  $L run --slots $j --mem 28 -- env $pert $envx nice -n 19 ionice -c3 /usr/bin/time -v -o $d/$tag.time \
    $R/venv/bin/python -m rang.gemclean -name $R/$d/$tag -j $j $ARGS "$@" $R/eso137-lband-B.ms > $d/$tag.log 2>&1
  echo "exit $? wall $(( $(date +%s)-t0 )) $(date -Is)" > $d/$tag.done
}
for n in 0 1 5; do one d1 $n 8 run-$n "RANG_DIAG_PICKS=$R/d1/run-$n.picks RANG_DIAG_MAXCYCLE=3" & sleep 5; done
one d1 0 4 run-0-j4 "RANG_DIAG_PICKS=$R/d1/run-0-j4.picks RANG_DIAG_MAXCYCLE=3" & sleep 5
for n in 0 1 2 3 4 5 6 7 8; do one d2 $n 8 run-$n "" -multiscale-max-scales 6 & sleep 5; done
wait
find eso137-lband-B.ms -type f -newer logs/ms.stamp > logs/ms-newer.txt
quota -s > logs/quota-end.txt 2>&1
date -Is > logs/all.done
