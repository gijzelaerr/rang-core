# Interleaved main / branch cal_apply timings (cut, shared lock): 3
# invocations x 3 runs per arm.  bash run476.sh NT NCH FIRST CHAIN
export RAYON_NUM_THREADS=4
M=/c/Users/gijsm/Github/rang/.venv/Scripts/python.exe
B=/c/Users/gijsm/Worktrees/rang/df-solve-485/.venv/Scripts/python.exe
for r in 1 2 3; do
  echo -n "main   "; PYTHONPATH= $M b476.py "$@" 3
  echo -n "branch "; $B b476.py "$@" 3
done
