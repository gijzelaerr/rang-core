# Interleaved goal-1-only ("g1", the 0bae4403 extension copied to $S/g1) vs
# goal 1 + 16-channel tiles ("tile", tile16-prototype.patch built into the worktree) Df timings
# (cut, shared lock): 3 x 3 per arm, then the full comparison of the outputs.
export RAYON_NUM_THREADS=4
B=/c/Users/gijsm/Worktrees/rang/df-solve-485/.venv/Scripts/python.exe
S=${S:?set S to a scratch directory}
NT=$1; NCH=$2
for r in 1 2 3; do
  echo -n "g1     "; PYTHONPATH=$S/g1 $B b485.py $NT $NCH 3 $S/g1_${NT}_${NCH}
  echo -n "tile   "; $B b485.py $NT $NCH 3 $S/tile_${NT}_${NCH}
done
$B cmp485.py $S/g1_${NT}_${NCH}.npz $S/tile_${NT}_${NCH}.npz
$B -c "import numpy as np, sys; a, b = np.load(sys.argv[1]), np.load(sys.argv[2]); print('tile vs g1 all arrays bit-identical:', all(np.array_equal(a[k], b[k]) for k in a.files))" $S/g1_${NT}_${NCH}.npz $S/tile_${NT}_${NCH}.npz
