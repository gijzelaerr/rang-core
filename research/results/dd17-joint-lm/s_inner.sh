#!/usr/bin/env bash
# S (section 5): one exclusive glacier hold, 16 threads; J, GS, LM interleaved 3x on O-X and B-X, cap 2000, 0.99 stop.
h=$(date +%-H); if [ $h -ge 4 ] && [ $h -lt 21 ]; then echo "S-REFUSED outside 21:00-04:00 ($(date -Iseconds))"; exit 3; fi
H=C:/Users/gijsm/Worktrees/rang/dd-lm-420; X=D:/rang/outputs/20261215-dd17-420/readings/S; mkdir -p $X
export RAYON_NUM_THREADS=16 OMP_NUM_THREADS=16 OPENBLAS_NUM_THREADS=16 MKL_NUM_THREADS=16
cd $H
for base in "OX O D:/rang/outputs/dd9-20261126/O/sky.npy" "BX B D:/rang/outputs/dd7-20261125/b/sky.npy"; do set -- $base
  for rep in 1 2 3; do for u in jacobi gauss-seidel joint_lm; do
    echo "S $1 $u rep$rep start $(date -Iseconds)"
    .venv/Scripts/python.exe -I tools/oracles/dd17/dd17.py point $X S-$1-$u-$rep $2 $3 $u --cap 2000 --stop 0.99 --one
  done; done
done
echo "S-INNER-DONE $(date -Iseconds)"
