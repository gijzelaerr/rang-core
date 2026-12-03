#!/bin/bash
# SPDX-License-Identifier: MIT
# The arms of p10-fourier-minor.md 9.3, after the merge of main with #71: merged_arms.sh STEP ...
# (smoke_main, smoke, arms, s3, mem, k8, sky; each under its own heavy-lock hold, RAYON_NUM_THREADS from it)
set -u
S=D:/rang/tmp/20261203-p10-default
F=D:/rang/tmp/20261130-run-speed
M=C:/Users/gijsm/Worktrees/rang/p10-main
W=C:/Users/gijsm/Worktrees/rang/p10-default
cd $W
J=$RAYON_NUM_THREADS
R=research/results/selfcal-sensitivity; P=research/results/p10-fourier-minor; L=research/results/multiscale-memlimit
MPY=$M/.venv/Scripts/python.exe; PY=$W/.venv/Scripts/python.exe
bench() { # configuration, checkout, out, options
  local c=$1 w=$2 o=$3; shift 3
  $PY tools/dev_bench.py $c --fixtures $F/fixtures --d-cfg $F/Dcfg --rang-core $w/.venv/Scripts/rang-core.exe \
    --threads $J --out $S/$o "$@" > $S/$o.log 2>&1; echo "$o rc $?"
}
arm() { # python, runs directory, suffix, gemclean options, arms.py options
  local py=$1 o=$2 s=$3 e=$4; shift 4
  $py $R/arms.py $S/smoke-main $S/$o off "--extra=$e" --suffix=$s --threads $J "$@"
}
OFF=-no-multiscale-fourier-resync
ON=-multiscale-fourier-resync
G="-multiscale-shape gaussian"
smoke_main() { # the pipeline with main: kept for the arms, and with the option
  bench dev-smoke $M smoke-main --keep
  $PY $R/image_stage.py $S/smoke-main $S/istage
  bench dev-smoke $M smoke-main-on --set "image.extra_args=[\"$ON\"]"
}
smoke() { # the branch switched off, the branch's default
  bench dev-smoke $W smoke-off --set image.multiscale_fourier_resync=false --expect $S/smoke-main/bench.json
  bench dev-smoke $W smoke-default --expect $S/smoke-main-on/bench.json
}
arms() {
  I="--argv-json $S/istage/argv.json --ms $S/istage/dev-smoke.ms"
  K="--argv-json $R/argv3k.json --ms $S/cut3k.ms"
  for c in final image 3k; do
    o=; [ $c = image ] && o=$I; [ $c = 3k ] && o=$K
    arm $MPY default-main/$c -plain "" $o
    arm $MPY default-main/$c -gauss "$G" $o
    arm $PY default-branch/$c -plain $OFF $o
    arm $PY default-branch/$c -gauss "$G" $o
    arm $PY default-branch/$c -default "" $o
    arm $PY default-branch/$c -explicit $ON $o
  done
  arm $PY default-branch/final -refused "$G $ON"
}
s3() {
  T="--argv-json $P/default-argv-s3.json --ms D:/rang/data/20261102-gemclean-bench-sims/s3.ms"
  arm $PY default-branch/s3 -plain $OFF $T
  arm $PY default-branch/s3 -default "" $T
}
mem() { # E against M, the settings of multiscale-memlimit.md 4
  B="-size 3072 3072 -channels-out 4 -nmiter 2 -wgridder-accuracy 1e-4 -j $J"
  for l in 8 44; do
    $PY $L/run.py $W/core/target/release/gemclean.exe $S/cut3k.ms $S/mem/3k-l$l-default -- $B -memory-limit $l
    $PY $L/run.py $W/core/target/release/gemclean.exe $S/cut3k.ms $S/mem/3k-l$l-off -- $B -memory-limit $l $OFF
    $PY $L/run.py $W/core/target/release/gemclean.exe $S/cut3k.ms $S/mem/3k-l$l-gauss -- $B -memory-limit $l $G
  done
  for k in 4 8; do # refusals at D's size
    $PY $L/run.py $W/core/target/release/gemclean.exe $S/cut3k.ms $S/mem/6k-k$k-l8-default -- ${B/3072 3072/6144 6144} -channels-out $k -memory-limit 8
    $PY $L/run.py $W/core/target/release/gemclean.exe $S/cut3k.ms $S/mem/6k-k$k-l8-off -- ${B/3072 3072/6144 6144} -channels-out $k -memory-limit 8 $OFF
  done
}
k8() { # 8 output channels
  B="-size 3072 3072 -channels-out 8 -nmiter 2 -wgridder-accuracy 1e-4 -j $J -memory-limit 24"
  $PY $L/run.py $M/core/target/release/gemclean.exe $S/cut3k.ms $S/k8/main --keep -- $B
  $PY $L/run.py $W/core/target/release/gemclean.exe $S/cut3k.ms $S/k8/off --keep -- $B $OFF
  $PY $L/run.py $W/core/target/release/gemclean.exe $S/cut3k.ms $S/k8/default --keep -- $B
  $PY $P/p10_score.py $S/k8/off $S/k8/default img
}
sky() { # dev-smoke-sky with two major cycles in both arms (docs/agents/dev-fixtures.md)
  bench dev-smoke-sky $W sky-off --set 'image.extra_args=["-nmiter","2"]' --set image.multiscale_fourier_resync=false
  bench dev-smoke-sky $W sky-default --set 'image.extra_args=["-nmiter","2"]' --expect $S/sky-off/bench.json
}
date -Is; sha256sum {$M,$W}/python/rang/_core.pyd {$M,$W}/core/target/release/gemclean.exe
for s in "$@"; do echo "$s $(date -Is) J=$J"; $s; done
echo "end $(date -Is)"
