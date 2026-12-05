import sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L

tt = L.tt
n = 256
f = np.arange(n)
x = np.linspace(-1, 1, n)
Bs = {"cubB": 2 - 0.5 * x + 0.6 * x**2 - 0.3 * x**3, "x3": 2 + 0.8 * x**3}
tt.OPTS.update(overlap=1, sd_scope="global")
tt.OPTS["sched_full"] = {7: [(7, 3)] * 3}
gs = []
for nm, B in Bs.items():
    for eta in (1e-3, 3e-3, 1e-2, 3e-2):
        A = B * (1 + eta * (-1.0) ** f)
        F = tt.template(
            A, np.ones(n, bool), "poly", 7, rule="full", clip=2.0, stop=0.0, nstages=3
        )
        gs.append(
            {
                "name": f"{nm}-{eta:g}",
                "A": A,
                "m0": A / F - 1,
                "range": max(4e-3, 1.5 * eta),
            }
        )
L.batch("d01", {"p7": {}, "p1": {"maxnpieces": 1}}, gs, seed=8001)
