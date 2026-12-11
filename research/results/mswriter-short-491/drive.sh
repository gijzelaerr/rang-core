#!/bin/bash
# drive.sh (nash): branch rebuild at the second commit, the micro-benchmark
# (main/branch interleaved x3), then dev-smoke and dev-cal lanes in parallel,
# each M B M B M B (dev-cal M B M B).
set -u
R=/home/gijs/rang-data/outputs/20261211-mswriter-short-491
WM=/home/gijs/Worktrees/rang/mswriter-short-491-main
WB=/home/gijs/Worktrees/rang/mswriter-short-491
L="python3 /home/gijs/Github/rang/tools/heavy_lock.py run"
cd $WB && git -c user.name="Gijs Molenaar" -c user.email=gijsmolenaar@gmail.com am -q $R/b2.patch
echo "branch $(git -C $WB log --oneline -1 | cut -c1-60)" >> $R/drive.log
cd $WB && $L --slots 8 --mem 16 -- nice -n 19 ionice -c3 env RUSTUP_TOOLCHAIN=1.93.1 CARGO_BUILD_JOBS=8 VIRTUAL_ENV=$WB/.venv $WB/.venv/bin/maturin develop --release --uv -q > $R/build-b2.log 2>&1
echo "build rc $? $(date -u +%T)" >> $R/drive.log
for i in 1 2 3; do
  $L --slots 2 --mem 8 -- nice -n 19 ionice -c3 bash $R/prof.sh $WM/.venv/bin/python main-$((i+1))
  $L --slots 2 --mem 8 -- nice -n 19 ionice -c3 bash $R/prof.sh $WB/.venv/bin/python branch-$i
done
echo "micro done $(date -u +%T)" >> $R/drive.log
lane() {  # lane <fixture> <n>
  local FX=$1 N=$2
  for i in $(seq 1 $N); do
    for arm in main branch; do
      W=$WM; [ $arm = branch ] && W=$WB
      EXP=(); [ -f $R/bench/$FX-main-1/bench.json ] && EXP=(--expect $R/bench/$FX-main-1/bench.json)
      echo "$FX $arm-$i start $(date -u +%T) load $(cut -d' ' -f1-3 /proc/loadavg)" >> $R/drive.log
      (cd $W && $L --slots 8 --mem 24 -- nice -n 19 ionice -c3 $W/.venv/bin/python tools/dev_bench.py $FX \
         --rang-core $W/.venv/bin/rang-core --threads 8 --out $R/bench/$FX-$arm-$i "${EXP[@]}" > $R/bench/$FX-$arm-$i.log 2>&1)
      echo "$FX $arm-$i rc $? end $(date -u +%T) load $(cut -d' ' -f1-3 /proc/loadavg)" >> $R/drive.log
    done
  done
}
mkdir -p $R/bench
lane dev-smoke 3 &
lane dev-cal 2 &
wait
echo DRIVE_DONE >> $R/drive.log
echo DONE > $R/drive.DONE
