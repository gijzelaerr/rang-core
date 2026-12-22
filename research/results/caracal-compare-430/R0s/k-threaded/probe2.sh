#!/bin/bash
# probe CubiCal's parallelism choice: probe.sh LABEL TBB(0|1) TCHUNK MAXCHUNKS [extra args]
D=$HOME/Build/tmp/20261219-cubical-tbb; S=$HOME/rang-data/oracles/caracal-1.2.2/images/stimela_cubical_1.7.8-dev.sif
lab=$1; tbb=$2; tc=$3; mc=$4; shift 4
env=""; [ "$tbb" = 1 ] && env="--env LD_LIBRARY_PATH=$D/t/tbb-2021.6.0.data/data/lib"
cd $D; mkdir -p "$D/out-$lab"
/usr/bin/time -f "TIME wall %e s cpu %U+%S rss %M" timeout 1500 singularity exec $env $S gocubical --data-ms $D/tiny.ms --data-column DATA --model-list MODEL_DATA \
 --sol-jones G --g-type f-slope --g-update-type phase-diag --g-time-int 120 --g-freq-int 0 \
 --data-time-chunk $tc --data-freq-chunk 0 --dist-ncpu 16 --dist-max-chunks $mc --sol-term-iters 50 \
 --madmax-enable 1 --madmax-threshold 0,10 --g-clip-low 0.5 --g-clip-high 2.0 --weight-column WEIGHT \
 --out-mode so --out-name $D/out-$lab/cc --out-plots 0 --log-memory 1 "$@" > $D/out-$lab/log.txt 2>&1
echo "== $lab rc=$?"; grep -a -i "TBB\|multi-process\|single-process\|OMP threads" $D/out-$lab/log.txt | sed 's/\x1b\[[0-9;]*m//g' | cut -c1-200 | head -6; tail -1 $D/out-$lab/log.txt
