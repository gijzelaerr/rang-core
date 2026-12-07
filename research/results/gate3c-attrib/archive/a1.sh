#!/bin/bash
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2
exec /usr/bin/time -v -o /home/gijs/rang-data/outputs/20261207-gate3c-attrib/logs/a1.time python3 /home/gijs/Worktrees/rang/gate3c-attrib/research/results/gate3c-attrib/scripts/attrib_a1.py /home/gijs/rang-data/outputs/20261207-gate3c-attrib/in /home/gijs/rang-data/outputs/20261207-gate3c-attrib/a1.json
