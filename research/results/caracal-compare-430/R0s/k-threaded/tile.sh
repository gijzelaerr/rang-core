#!/bin/bash
# One real CubiCal tile, K's argv (tier 1: chunk 120, max-chunks 1), TBB sandbox, --dist-nthread N
# tile.sh LABEL NTHREAD   (copy of R0 K's corr.ms; --out-mode so writes no visibilities)
D=/home/gijs/Build/tmp/20261219-cubical-tbb2; MS=$D/corr.ms; lab=$1; nt=$2
mkdir -p $D/out-$lab
/usr/bin/time -f "TIME wall %e s cpu %U+%S rss %M" apptainer exec $D/sbx gocubical --data-ms $MS --data-column DATA --model-list MODEL_DATA \
 --sol-jones G --g-type f-slope --g-update-type phase-diag --g-time-int 120 --g-freq-int 0 \
 --data-time-chunk 120 --data-freq-chunk 0 --dist-ncpu 16 --dist-max-chunks 1 --dist-nthread $nt --sol-term-iters 50 \
 --madmax-enable 1 --madmax-threshold 0,10 --g-clip-low 0.5 --g-clip-high 2.0 --weight-column WEIGHT \
 --out-mode so --out-name $D/out-$lab/cc --out-plots 0 --log-memory 1 --data-single-tile 0 > $D/out-$lab/log.txt 2>&1
echo "rc=$?" >> $D/out-$lab/log.txt
