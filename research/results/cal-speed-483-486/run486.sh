export RAYON_NUM_THREADS=4
M=/c/Users/gijsm/Github/rang/.venv/Scripts/python.exe
B=/c/Users/gijsm/Worktrees/rang/cal-speed-483-486/.venv/Scripts/python.exe
for kind in 0 1; do for r in 1 2 3; do
  echo -n "main   "; $M b486.py 2 1024 $kind 3
  echo -n "branch "; $B b486.py 2 1024 $kind 3
done; done
