#!/bin/bash
# R3 fetch (amendment 5): the pre-registered scans of 1752217944 only.
R=$HOME/rang-data/outputs/20261214-caracal-compare-R3
V=$HOME/rang-data/uhf-s/venv
cd $R
echo "$(date -Is) fetch start" >> logs/chain.log
python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 1 --mem 4 -- nice -n 19 ionice -c3 \
  /usr/bin/time -v -o logs/fetch.time \
  python3 $HOME/Github/rang/research/results/e2-acceptance-scripts/e2_diskguard.py --path $R --min-free-gib 200 --min-quota-gib 300 --log logs/fetch-guard.jsonl -- \
  $V/bin/python scripts/uhfs_fetch.py links-r3.txt mvf --cbid 1752217944 \
    --scans 1 3 5 9 13 17 19 21 23 25 27 29 31 33 35 39 43 48 50 --workers 6 --max-mbps 40 --max-lost 0.0045 > logs/fetch.log 2>&1
rc=$?
echo "$(date -Is) fetch end rc=$rc" >> logs/chain.log
