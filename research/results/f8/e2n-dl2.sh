#!/bin/bash
# F8 arm D (research/f8-flagger.md, amendment F8-2 item 6): E2-N's block 1735268787 through DL2's
# own route and pins, queued behind the UHF gate like every F8 job.
# 1. DL2's pin rebuilt: a detached worktree at DL2's teacher commit 4bb29720 with its own .venv
#    (DL2's dl2-data worktree and venvs are gone from nash); its _core's sha256 is compared with
#    the labels' pin ce8d03ce...; whether or not it matches, the pin's T is checked flag for flag
#    against DL2's stored label on 1573212012 scan 51 (a 2 GB calibrator scan); a difference stops.
# 2. meta + plan from the local RDB (e2n_dl2.py prepare), DL2's dl2_run.py converts per scan
#    (katdal 0.23 / mvftoms from ~/rang-data/uhf-s/venv, DL2's katdal version), dl2_teach.py
#    rang,aoflagger labels with DL2's images, then e2n_dl2.py stage1 for --extra-blocks.
source $(dirname $0)/common.sh
PIN=$HOME/Worktrees/rang/dl2-pin; R2=$O/e2n-dl2; CHK=$O/dl2-pin-check
S2=$PIN/research/results/dl2-scripts; PYK=$HOME/rang-data/uhf-s/venv/bin/python
WANT=ce8d03ce6739d15d65a24cf8495d46527d1862f1ef69d8093c069e3f2162c3c9
[ -d $PIN ] || git -C $HOME/Github/rang worktree add --detach $PIN 4bb29720c03240157f2656e013f1f260dffd0eab || exit 1
job dl2pin-venv 8 16 bash -c "cd $PIN && { [ -x .venv/bin/python ] || uv venv -q .venv; } && uv pip install -q --python .venv/bin/python --index-url https://pypi.org/simple -r pyproject.toml maturin && CARGO_BUILD_JOBS=8 .venv/bin/maturin develop --release -q" || exit 1
GOT=$(sha256sum $PIN/python/rang/_core*.so | cut -d" " -f1); log "dl2 pin core sha256 $GOT (labels' pin $WANT)"
# dl2_teach.py reads ROOT/strategies (checked there against its pinned hashes)
for r in $CHK $R2; do mkdir -p $r/strategies; cp -n $C/strategies/* $r/strategies/; done
# T identity on a labelled scan, in a check root of links to DL2's frozen MS and manifest
mkdir -p $CHK/ms/1573212012 $CHK/manifests/1573212012
ln -sfn $C/ms/1573212012/scan051.ms $CHK/ms/1573212012/scan051.ms
for f in scan051.json scan051.sha256; do ln -sfn $C/manifests/1573212012/$f $CHK/manifests/1573212012/$f; done
$PIN/.venv/bin/python -c "
import json;b=json.load(open('$C/manifests/1573212012.json'));b['scans']=[s for s in b['scans'] if s['scan']==51]
json.dump(b,open('$CHK/manifests/1573212012.json','w'),indent=1)"
job dl2pin-check 4 16 bash -c "cd $CHK && $PIN/.venv/bin/python -u $S2/dl2_teach.py $CHK rang 1573212012 --scans 51 --threads 4" || exit 1
cmp -s $CHK/labels/rang/1573212012/scan051/flag.npy $C/labels/rang/1573212012/scan051/flag.npy \
  && log "dl2 pin check: T on 1573212012 scan 51 identical to DL2's label" \
  || { log "dl2 pin check: T differs from DL2's label; E2-N not labelled (amendment needed)"; exit 1; }
[ -f $HOME/rang-data/outputs/e2n-20261116/mvf/fetch-receipt.json ] || { log "e2n-dl2 stops: E2-N's MVF was removed on 2026-12-01 (MVF-REMOVED.txt); arm D's route needs it back"; touch $O/e2n-dl2.failed; exit 1; }
job e2n-prepare 2 8 $PYK $W/research/results/f8/e2n_dl2.py prepare $R2 $HOME/rang-data/outputs/e2n-20261116/mvf $S2 || exit 1
job e2n-convert 4 32 bash -c "cd $R2 && $PYK -u $S2/dl2_run.py $R2 1735268787 --linkfile /dev/null --workers 4" || exit 1
job e2n-teach 8 48 bash -c "cd $R2 && $PIN/.venv/bin/python -u $S2/dl2_teach.py $R2 rang,aoflagger 1735268787 --threads 8" || exit 1
job e2n-stage1 1 2 $PYK $W/research/results/f8/e2n_dl2.py stage1 $R2 || exit 1
touch $O/e2n-dl2.done; log "e2n-dl2 done: arm D's --extra-blocks root $R2"
