# Interleaved main / branch cal_apply timings (cut): 3 invocations x 3 runs
# per arm, with #476's bench (b476.py, copied unchanged).
#   bash run511.sh NT NCH FIRST CHAIN
# For the exclusive arms: python tools/heavy_lock.py run -- bash run511.sh ...
export RAYON_NUM_THREADS=${THREADS:-4}
M=/c/Users/gijsm/Github/rang/.venv/Scripts/python.exe
B=/c/Users/gijsm/Worktrees/rang/apply-rows-511/.venv/Scripts/python.exe
for r in 1 2 3; do
  echo -n "main   "; PYTHONPATH= $M b476.py "$@" 3
  echo -n "branch "; PYTHONPATH= $B b476.py "$@" 3
done
