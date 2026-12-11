unset PYTHONPATH
P=<worktree>/.venv/Scripts/python.exe
for x in f g h; do $P <scratch>/stress497.py <worktree> <work>/$x 600 > <work>/$x.log 2>&1 & done
wait
