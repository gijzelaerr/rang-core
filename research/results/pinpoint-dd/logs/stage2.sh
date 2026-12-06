set -e
W=C:/Users/gijsm/Worktrees/rang/pinpoint-dd; R=D:/rang/outputs/20261205-pinpoint-dd; PY=$W/.venv/Scripts/python.exe
export RAYON_NUM_THREADS=8
cd $W
t=$(date +%s); $PY tools/oracles/pinpoint_dd/ppdd.py k3pre $R > $R/logs/k3pre.log 2>&1; echo "k3pre rc=$? $(( $(date +%s)-t )) s"
t=$(date +%s); $W/.venv/Scripts/gemclean.exe -name $R/img/rt -data-column PINPOINT_TEST -no-update-model-required -size 2880 2880 -scale 3asec -weight briggs 0 -channels-out 4 -join-channels -fit-spectral-pol 2 -niter 1000 -mgain 0.8 -auto-threshold 1 -multiscale -nmiter 20 -memory-limit 16 -j 8 $R/img.ms > $R/logs/gemclean-rt.log 2>&1; echo "gemclean rt rc=$? $(( $(date +%s)-t )) s"
t=$(date +%s); $PY tools/oracles/pinpoint_dd/ppdd.py k3 $R > $R/logs/k3.log 2>&1; echo "k3 rc=$? $(( $(date +%s)-t )) s"
