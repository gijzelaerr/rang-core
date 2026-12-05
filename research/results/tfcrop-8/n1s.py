# n1s.py ARM : search template variants directly on V8's N1 probe (b05; labelled probe)
import json, sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
sys.path.insert(0, "C:/Users/gijsm/Worktrees/rang/tfcrop-8/tools/oracles/casa")
import numpy as np, cand as C
from rang import tfcrop
import tfcrop_probe_eval as pe

B = "D:/rang/outputs/v8-tfcrop-20261116/probes/b05"
arm = sys.argv[1]
m = {"p1": 1, "p2": 2, "p3": 3, "p5": 5, "p7": 7, "line": 1}[arm]
casa = pe.load_flags(f"{B}/out/N1.{arm}.npz")
P = [(a, casa[b::nbl, :, c]) for b, c, _n, a, nbl in pe.planes(B, "N1")]


def ev(label, fn):
    wr = tp = ng = nc = eq = 0
    for a, fl in P:
        A = a.mean(axis=0)
        F = fn(A)
        u = a / F[None] - 1
        g = tfcrop.row_flags(u, np.ones(u.shape, bool), 3.0)
        wr += int((g != fl).sum())
        tp += int((g & fl).sum())
        ng += int(g.sum())
        nc += int(fl.sum())
        eq += bool((g == fl).all())
    print(
        f"{arm} {label:40s} wrong {wr:6d} eq {eq} P {tp / ng:.4f} R {tp / nc:.4f}",
        flush=True,
    )


v = None
exec(open(sys.argv[2]).read())
