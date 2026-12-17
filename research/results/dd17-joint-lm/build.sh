#!/usr/bin/env bash
# Build a stage worktree at its recorded commit (amendment 2 ruling): venv + release extension.
set -eu
sha=$1
WT=C:/Users/gijsm/Worktrees/rang/dd17-b-$sha
[ -d "$WT" ] || git -C C:/Users/gijsm/Github/rang worktree add --detach "$WT" $sha
cd "$WT"
[ -d .venv ] || uv venv -q -p 3.14 .venv
uv pip install -q -p .venv/Scripts/python.exe --index-url https://pypi.org/simple numpy==2.5.4 scipy==1.18.1 maturin==1.16.0 astropy==8.0.3 pyyaml
s=$(date +%s)
VIRTUAL_ENV="$WT/.venv" PATH="$WT/.venv/Scripts:$PATH" python C:/Users/gijsm/Github/rang/tools/heavy_lock.py run --slots 8 --mem 8 -- "$WT/.venv/Scripts/maturin.exe" develop --release -q
echo "build $sha $(( $(date +%s)-s ))s" >> /d/rang/outputs/20261215-dd17-420/builds.log
ls "$WT/.venv/Scripts/gemclean.exe" "$WT/python/rang/"_core*.pyd
echo "BUILD-DONE $sha"
