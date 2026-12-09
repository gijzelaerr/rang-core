# SPDX-License-Identifier: MIT
# bench.sh <arm> <fixture> <tag> [dev_bench args...]: one dev_bench run of an arm
# (nash, run from the arm's checkout so that dev_bench records its commit).
set -e
ARM=$1; FIX=$2; TAG=$3; shift 3
B=~/Build/tmp/20261209-reader-nozero; R=~/rang-data/outputs/20261209-reader-nozero
OUT=$R/$FIX-$TAG-$ARM
mkdir -p $R
export PHASE_OUT=$OUT.phases.jsonl
rm -f $PHASE_OUT
echo "start $(date -u +%FT%TZ) load $(cut -d' ' -f1-3 /proc/loadavg) held ${RANG_HEAVY_LOCK_HELD:-unset}" > $OUT.notes
$B/$ARM-venv/bin/python tools/dev_bench.py $FIX --rang-core $B/$ARM-venv/bin/rang-core-timed \
  --threads 8 --out $OUT "$@"
echo "end $(date -u +%FT%TZ) load $(cut -d' ' -f1-3 /proc/loadavg)" >> $OUT.notes
