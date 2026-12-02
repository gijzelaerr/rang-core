#!/bin/bash
# SPDX-License-Identifier: MIT
# S3 replay, 3 cycles, -j 16, no -multiscale-cache-gb: peak against -memory-limit and the FITS hash.
# Usage, inside one exclusive hold: verify.sh TAG ARM=EXE... -- "PATH LIMIT [EXTRA...]"...
O=/d/rang/tmp/20261202-gemmem
PY=/c/Users/gijsm/Worktrees/rang/gemclean-mem/.venv/Scripts/python.exe
PEAK=C:/Users/gijsm/Github/rang/research/results/gemclean-memlimit/scripts/peak.py
SCALES=0,21.602083646195844,43.20416729239169,86.40833458478338,172.81666916956675,345.6333383391335,691.266676678267,1382.533353356534
T=$1; shift; ARMS=()
while [ "$1" != "--" ]; do ARMS+=("$1"); shift; done; shift
for c in "$@"; do
  set -- $c; p=$1; l=$2; shift 2; extra="$*"
  opt=""; [ $p = fou ] && opt="-multiscale-fourier-resync"
  for arm in "${ARMS[@]}"; do
    a=${arm%%=*}; exe=${arm#*=}; d=$O/verify-$T/$p-L$l$(echo "$extra" | tr -d ' ')-$a; mkdir -p $d
    lim=""; [ $l != none ] && lim="-memory-limit $l"
    RANG_PEAK_JSON=$(cygpath -m $d/peak.json) $PY $PEAK $exe -name $(cygpath -m $d/run) -size 4096 4096 -scale 1asec \
      -channels-out 4 -niter 1000000 -nmiter 3 -mgain 0.9 -auto-threshold 3 -join-channels -fit-spectral-pol 2 \
      -multiscale -multiscale-scales $SCALES $opt -j 16 $lim $extra -replay $(cygpath -m $O/dump/replay) > $d/out.txt 2>&1
    rc=$?
    $PY - $(cygpath -m $d) $l $rc <<'PYEOF'
import glob, hashlib, json, re, sys
d, l, rc = sys.argv[1:]
p = json.load(open(d + "/peak.json"))
t = open(d + "/out.txt", errors="replace").read()
h = hashlib.sha256()
for f in sorted(glob.glob(d + "/*.fits")):
    h.update(open(f, "rb").read())
w = re.search(r"(\d+) of (\d+) channels at once", t)
c = re.search(r"clean ([\d.]+) s", t)
print(d.split("/")[-1], "rc", rc, "peak GiB %.3f" % (p["largest_kib"] / 2**20), "limit", l, "lanes", w and w[0][:6], "clean", c and c[1], "fits", h.hexdigest()[:16], flush=True)
PYEOF
  done
done
