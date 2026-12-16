#!/usr/bin/env bash
# #415 on nash: build (shared), prep (shared), then one exclusive hold for the
# 2,000-row pair and three full-size recurrence runs at 32 threads.
set -u
source ~/.rang-env.sh
W=/home/gijs/Worktrees/rang/timing-415
R=/home/gijs/rang-data/outputs/20261216-timing-415
D=/home/gijs/rang-data/outputs/uhf-gate-20261126/D
LSM=/home/gijs/rang-data/uhf/reference/hhhy-4r55/fitted.PKS1934.UBand.wsclean.cat.txt
L="python3 /home/gijs/Github/rang/tools/heavy_lock.py"
S=$W/research/results/timing-415/time_model_415.py
cd $R
if ! grep -q BUILD-DONE logs/build.log 2>/dev/null; then
  s=$(date +%s); $L run --slots 8 --mem 16 -- nice -n 19 ionice -c3 bash $W/research/results/timing-415/build.sh > logs/build.log 2>&1; echo "exit $? wall $(( $(date +%s)-s ))" > logs/build.done
  grep -q BUILD-DONE logs/build.log || exit 1
fi
P=$R/venv/bin/python
if [ ! -f $R/d1934.npz ]; then
  s=$(date +%s); $L run --slots 2 --mem 12 -- nice -n 19 ionice -c3 $P $S prep $D/1752418159.ms $LSM $D/R/model-row-rows.npy $R/d1934.npz > logs/prep.log 2>&1; echo "exit $? wall $(( $(date +%s)-s ))" > logs/prep.done
  [ -f $R/d1934.npz ] || exit 1
fi
cat > $R/timed.sh <<EOT
#!/usr/bin/env bash
set -u
export RAYON_NUM_THREADS=32
unset RANG_PREDICT_METHOD
date -Is; nproc; uptime
/usr/bin/time -v -o $R/logs/pair.time $P $S pair $R/d1934.npz $LSM $R/pair.json --threads 8 32
/usr/bin/time -v -o $R/logs/full.time $P $S full $R/d1934.npz $LSM $R/full.json --threads 32 --repeats 3
date -Is; uptime
EOT
s=$(date +%s); $L run -- nice -n 19 ionice -c3 bash $R/timed.sh > logs/timed.log 2>&1; echo "exit $? wall $(( $(date +%s)-s )) start $s" > logs/timed.done
