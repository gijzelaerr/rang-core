set -e
W=C:/Users/gijsm/Worktrees/rang/pinpoint-dd; R=D:/rang/outputs/20261205-pinpoint-dd; PY=$W/.venv/Scripts/python.exe
export RAYON_NUM_THREADS=8
cd $W
echo "setup kept"
t=$(date +%s); $PY tools/oracles/pinpoint_dd/ppdd.py k2 $R > $R/logs/k2.log 2>&1; echo "k2 rc=$? $(( $(date +%s)-t )) s"
mkdir -p $R/img
t=$(date +%s); $W/.venv/Scripts/gemclean.exe -name $R/img/fit -data-column DATA -size 2880 2880 -scale 3asec -weight briggs 0 -channels-out 4 -join-channels -fit-spectral-pol 2 -niter 1000000 -mgain 0.8 -auto-threshold 1 -auto-mask 4 -multiscale -nmiter 20 -memory-limit 16 -j 8 $R/img.ms > $R/logs/gemclean-fit.log 2>&1 || true; echo "gemclean fit $(( $(date +%s)-t )) s"
