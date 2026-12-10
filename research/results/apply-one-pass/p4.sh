#!/bin/bash
# processes=4 arms, plain rang-core (spawn workers cannot import the profiling shim)
W=~/Worktrees/rang/apply-one-pass
BR=$(git -C ~/Github/rang rev-parse bundle/apply-one-pass)
for a in m b; do
  [ $a = m ] && git -C $W checkout -q --detach fb8aa11e || git -C $W checkout -q --detach $BR
  EXP=(); [ $a = b ] && EXP=(--expect /home/gijs/rang-data/outputs/20261209-apply-one-pass/smoke-p4-m/bench.json)
  cd $W && .venv/bin/python tools/dev_bench.py dev-smoke --rang-core $W/.venv/bin/rang-core --threads 8 --out /home/gijs/rang-data/outputs/20261209-apply-one-pass/smoke-p4-$a --set data.processes=4 "${EXP[@]}" > /home/gijs/rang-data/outputs/20261209-apply-one-pass/smoke-p4-$a.notes 2>&1
  echo "rc $? $(date -u +%FT%TZ)" >> /home/gijs/rang-data/outputs/20261209-apply-one-pass/smoke-p4-$a.notes
done
git -C $W checkout -q --detach $BR
echo P4_DONE
