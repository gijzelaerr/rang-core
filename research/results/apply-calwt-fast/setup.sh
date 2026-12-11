#!/bin/bash
# setup.sh: the run root, the base worktree at origin/main, its venv (release extension)
set -u
R=~/rang-data/outputs/20261210-apply-calwt-fast
mkdir -p $R
git -C ~/Github/rang fetch -q origin
git -C ~/Github/rang worktree add --detach ~/Worktrees/rang/apply-calwt-fast-main origin/main > $R/setup.log 2>&1
git -C ~/Github/rang worktree add ~/Worktrees/rang/apply-calwt-fast -b apply-calwt-fast origin/main >> $R/setup.log 2>&1
cat > $R/venv.sh <<'EOS'
#!/bin/bash
# venv.sh <worktree>: the worktree venv with the extension built in release mode
set -u
W=$1
export RUSTUP_TOOLCHAIN=1.93.1 UV_INDEX_URL=https://pypi.org/simple CARGO_BUILD_JOBS=8
cd $W
[ -x .venv/bin/python ] || uv venv -q -p 3.12 .venv
s=$(date +%s)
uv pip install -q --python .venv/bin/python -e ".[test,beam]" maturin pyyaml
echo "venv $W $(( $(date +%s) - s )) s rc $?"
EOS
chmod +x $R/venv.sh
for n in apply-calwt-fast-main apply-calwt-fast; do
  nohup bash -c "python3 \$HOME/Github/rang/tools/heavy_lock.py run --slots 8 --mem 16 -- nice -n 19 ionice -c3 bash $R/venv.sh \$HOME/Worktrees/rang/$n > $R/venv-$n.log 2>&1; echo DONE > $R/venv-$n.DONE" > /dev/null 2>&1 &
done
echo started
