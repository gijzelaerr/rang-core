#!/bin/bash
# F8 validation chain for arms B, S and P (research/f8-flagger.md, sections 3 and 7): the
# hand-written kernel path, so F7's tau rule, screen and complete scorer apply unchanged.
# Prerequisites (each checked): the venv, the F4-era copy, the AOFlagger 3.5 image.
# Bookings from tool-timings.md's F7 peaks + 30 % or more: target train shards 165 GB -> 200,
# validation 21 -> 32, trainer 56 -> 72 (targets), 148 -> 180 (calibrators), tau 29 -> 40.
source $(dirname $0)/common.sh
[ -x $PY ] || { log "no venv"; exit 1; }
$PY $W/research/results/f8/dry_check.py > $O/dry-check.log 2>&1 || { log "dry check FAILED (dry-check.log)"; touch $O/val-bsp.failed; exit 1; }
[ -f $D/copy.done ] || { log "no F4-era copy (copy.done)"; exit 1; }
if [ ! -f $SIF ]; then  # F5-F7's image went with their run roots: rebuild from the pinned Dockerfile
  mkdir -p $O/images
  # glacier's original image (Id 383ec2a346bc, the a-flag-aoflagger.md pin), `docker save`d to
  # $O/images/rang-aflag-aoflagger_3.5.0.tar on 2026-11-29; a rebuild from the Dockerfile otherwise
  TAR=$O/images/rang-aflag-aoflagger_3.5.0.tar
  SRC="docker-archive://$TAR"; [ -f $TAR ] || SRC="docker-daemon://rang-aflag-aoflagger:3.5.0"
  job image 4 8 bash -c "{ [ -f $TAR ] || docker build -q -t rang-aflag-aoflagger:3.5.0 tools/oracles/aoflagger; } && apptainer build $SIF $SRC && apptainer exec $SIF dpkg-query -W aoflagger libaoflagger0 python3-casacore python3-numpy liblua5.3-0 > $O/images/debs.txt" || exit 1
  grep -q "^aoflagger	3.5.0-1kern1$" $O/images/debs.txt || { log "rebuilt image's aoflagger is not 3.5.0-1kern1 (a-flag-aoflagger.md pin)"; exit 1; }
fi
job build 8 16 env CARGO_BUILD_JOBS=8 $W/.venv/bin/maturin develop --release -q || exit 1
job test 4 8 $PY -m pytest -q -p no:cacheprovider tests/test_f5_flag.py tests/test_f8_net.py || exit 1
job sims-train 4 16 $PY examples/f2_simulate.py $D/outputs/f2-20261106-02-sim-train f2sim-1 f2sim-2 f2sim-3 || exit 1
job sims-val 4 16 $PY examples/f2_simulate.py $D/outputs/f2-20261106-01-sim-v f2sim-v || exit 1
job fetch-reserved 2 4 $PY examples/f5_fetch.py $D/outputs/f5-20261120-reserved-fetch || exit 1
RES=$D/outputs/f5-20261120-reserved-fetch/objects
arm(){ a=$1; K=$2; L=$3; extra=$4; trainx=$5; R=$O/$a-$K; mkdir -p $R
  FL=$FLT; [ $K = calibrator ] && FL=$FLC
  SA="--class $K --level $L --degree 1 --flags-from $FL --data-root $D --sarao-root $C --ao-sif $SIF"
  F4R="--f4-realisations 8"; RL=""; [ $K = calibrator ] && { F4R=""; RL="--reserved-luno $RES"; }
  SM=32; { [ $K = calibrator ] || [ $a = P ]; } && SM=64  # peaks: target 21 GB with the 2026-12-03 loader, calibrator 33 GB; P's twins not measured
  if [ $a = B ]; then
    job $a-$K-shards-validation 8 32 $PY examples/f6_shards.py $R/shards --role validation $SA || return 1
  else  # S and P share B's validation shards
    mkdir -p $R/shards/$K; ln -sfn $O/B-$K/shards/$K/validation $R/shards/$K/validation
  fi
  job $a-$K-shards-train 8 $SM $PY examples/f6_shards.py $R/shards --role train $SA $F4R $RL $extra || return 1
  M=72; [ $K = calibrator ] && M=180
  job $a-$K-train 12 $M $PY examples/f5_train.py $R/shards/$K $R/train/seed-2 --seed 2 --steps 30000 --device cpu --balance-real $trainx || return 1
  job $a-$K-tau 8 40 $PY examples/f6_tau.py $R/tau --class $K --train-dir $R/train --shards $R/shards --level $L --degree 1 --flags-from $FL --data-root $D --sarao-root $C || return 1
  $PY -c "
import json;m=json.load(open('$R/tau/method.json'));m['kappa']=None;m['method']='N5';m['note']='F8 arm $a: level $L, W4 off'
json.dump(m,open('$R/method.json','w'),indent=1)"
  if [ $K = target ]; then
    for s in eso:10 sarao:1678312253:36 sarao:1678312253:40 sarao:1678312253:44; do
      job $a-$K-screen-${s//:/-} 8 32 $PY examples/f7_gdrop_arms.py $R/screen-${s//:/-}.json --method $R/method.json --set $s --data-root $D --sarao-root $C --f8-development || return 1
    done
  else
    job $a-$K-screen-luno-7 8 32 $PY examples/f7_gdrop_arms.py $R/screen-luno-MAIN_7.json --method $R/method.json --set luno:MAIN_7 --data-root $D || return 1
  fi
  log "$a $K screened; complete scorer by research/results/f8/val-score.sh once the screen passes (section 7)"
}
# validation shards first (B), then the arms side by side; the lock serialises by bookings
arm B target 70 "" "" && { arm S target 70 --subarrays "" & arm P target 70 "--subarrays --twins" --pairs & }
arm B calibrator 20 "" "" && { arm S calibrator 20 --subarrays "" & arm P calibrator 20 "--subarrays --twins" --pairs & }
wait; finish val-bsp $(markers B S P)
