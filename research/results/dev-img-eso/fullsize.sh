#!/bin/bash
# SPDX-License-Identifier: MIT
# fullsize.sh: nash, the scorer check of research/dev-img-eso.md amendment A1:
# M0 and M1 at full size on the regenerated data with the command of
# research/results/wide-mask/arms.sh, laid out as tools/dev_img_cut.py reads
# it (fullsize/<arm>/image-*, arm.json); M1's mask from this M0.
set -u
source ~/.rang-env.sh
R=~/rang-data/outputs/20261212-dev-img-eso
W=~/Worktrees/rang/dev-img-eso
PY=$W/.venv/bin/python
cd $R || exit 1
mkdir -p fullsize
nice -n 19 ionice -c3 find eso137-lband-B.ms -type f -exec cat {} + > /dev/null
arm() {
  name=$1; shift
  [ -f logs/fullsize-$name.done ] && return
  mkdir -p fullsize/$name
  date -Is > logs/fullsize-$name.start
  s0=$(date +%s.%N)
  nice -n 19 ionice -c3 python3 ~/Github/rang/tools/heavy_lock.py run --slots 8 --mem 48 -- \
    /usr/bin/time -v -o logs/fullsize-$name.time $PY -m rang.gemclean -name fullsize/$name/image \
    -size 4800 4800 -scale 1.5asec -weight briggs -0.5 -niter 3000000 -mgain 0.8 -nmiter 25 \
    -auto-threshold 1.0 -wgridder-accuracy 0.0001 -channels-out 6 -join-channels \
    -fit-spectral-pol 3 "$@" -multiscale -data-column CORRECTED_DATA -field 1 -scans 9,10,11 \
    -unit-weights -no-update-model-required -memory-limit 31 \
    $R/eso137-lband-B.ms > fullsize/$name/gemclean.log 2>&1
  rc=$?
  echo "exit $rc $(date -Is)" > logs/fullsize-$name.done
  # seconds: gemclean's elapsed wall of the .time file (the lock wait is not in it)
  $PY - "$name" "$rc" "$*" > fullsize/$name/arm.json <<'PY'
import json, re, sys
name, rc, args = sys.argv[1], int(sys.argv[2]), sys.argv[3].split()
text = open(f"logs/fullsize-{name}.time").read()
parts = re.search(r"Elapsed.*: ([\d:.]+)", text).group(1).split(":")
seconds = sum(float(p) * 60**i for i, p in enumerate(reversed(parts)))
rss = int(re.search(r"Maximum resident set size \(kbytes\): (\d+)", text).group(1))
print(json.dumps({"arm": name, "args": args, "threads": 8, "exit": rc, "seconds": seconds,
                  "max_rss_kb": rss, "ms": "eso137-lband-B.ms (CORRECTED_DATA, field 1, scans 9,10,11)"}, indent=1))
PY
}
arm M0 -auto-mask 4.0
grep -q "^exit 0 " logs/fullsize-M0.done || exit 1
if [ ! -f fullsize/m1.fits ]; then
  $PY $W/tools/dev_img_cut.py masks --out fullsize > logs/fullsize-masks.log 2>&1 || exit 1
fi
arm M1 -fits-mask fullsize/m1.fits
$PY $W/tools/dev_img_cut.py read --out fullsize \
  --full-size $W/research/results/wide-mask/score.json > logs/fullsize-read.log 2>&1
echo "exit $? $(date -Is)" > logs/fullsize.done
