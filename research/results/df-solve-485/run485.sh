# Interleaved main / branch Df timings (cut, shared lock): 3 x 3 per arm.
export RAYON_NUM_THREADS=4
M=/c/Users/gijsm/Github/rang/.venv/Scripts/python.exe
B=/c/Users/gijsm/Worktrees/rang/df-solve-485/.venv/Scripts/python.exe
S=${S:?set S to a scratch directory}
NT=$1; NCH=$2
for r in 1 2 3; do
  echo -n "main   "; PYTHONPATH= $M b485.py $NT $NCH 3 $S/main_${NT}_${NCH}
  echo -n "branch "; $B b485.py $NT $NCH 3 $S/branch_${NT}_${NCH}
done
$B cmp485.py $S/main_${NT}_${NCH}.npz $S/branch_${NT}_${NCH}.npz
