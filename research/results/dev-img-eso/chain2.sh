#!/bin/bash
# SPDX-License-Identifier: MIT
# chain2.sh: nash, research/dev-img-eso.md sections 3 to 5: build candidate 1
# and run its hindcast under one lock hold; candidate 2 only if candidate 1 is
# accepted with every arm a reading (M1 to M3 exit 0, M4 exit 0 or stopped at
# its limit: a crashed arm is not a reading).
set -u
source ~/.rang-env.sh
R=~/rang-data/outputs/20261212-dev-img-eso
W=~/Worktrees/rang/dev-img-eso
LOCK="python3 $HOME/Github/rang/tools/heavy_lock.py run"
cd $W || exit 1
candidate() {
  name=$1; out=$2
  if [ ! -f $R/logs/build-$name.done ]; then
    date -Is > $R/logs/build-$name.start
    nice -n 19 ionice -c3 $LOCK --slots 2 --mem 16 -- /usr/bin/time -v -o $R/logs/build-$name.time \
      .venv-fx/bin/python tools/dev_fixtures.py build $name --source $R/eso137-lband-B.ms \
      > $R/logs/build-$name.log 2>&1
    echo "exit $? $(date -Is)" > $R/logs/build-$name.done
  fi
  grep -q "^exit 0 " $R/logs/build-$name.done || return 2
  if [ ! -f $R/logs/$out.done ]; then
    nice -n 19 ionice -c3 find ~/rang-data/dev-fixtures/$name/$name.ms -type f -exec cat {} + > /dev/null
    date -Is > $R/logs/$out.start
    nice -n 19 ionice -c3 $LOCK --slots 8 --mem 48 -- /usr/bin/time -v -o $R/logs/$out.time \
      .venv/bin/python tools/dev_img_cut.py hindcast --fixture $name --out $R/$out \
      --full-size research/results/wide-mask/score.json > $R/logs/$out.log 2>&1
    echo "exit $? $(date -Is)" > $R/logs/$out.done
  fi
  .venv/bin/python - $R/$out <<'PY'
import json, sys
t = json.load(open(sys.argv[1] + "/terms.json"))
ok = t["acceptance"]["accepted"]
for arm in ("M1", "M2", "M3"):
    ok = ok and t[arm]["exit"] == 0
ok = ok and (t["M4"]["exit"] == 0 or "stopped_after" in t["M4"])
sys.exit(0 if ok else 1)
PY
}
candidate dev-img-eso hindcast
rc=$?
if [ $rc -eq 0 ]; then
  candidate dev-img-eso-600 hindcast-600
  rc="0 candidate-2:$?"
fi
echo "exit $rc $(date -Is)" > $R/logs/chain2.done
