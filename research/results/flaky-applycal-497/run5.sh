unset PYTHONPATH
P=<worktree>/.venv/Scripts/python.exe
for x in m n o; do $P <scratch>/stress497.py <worktree> <work>/$x 400 > <work>/$x.log 2>&1 & done
wait
