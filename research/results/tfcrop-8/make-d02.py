# d02: steep low-end excess on a flat band (line and poly arms), to read CASA's final kept set at a curved end
import sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L, cand as C

n = 256
f = np.arange(n)
eta = 0.01
gs = []
for h, W in (
    (0.3, 30),
    (0.3, 60),
    (0.6, 40),
    (1.0, 40),
    (0.15, 40),
    (0.6, 80),
    (1.0, 20),
    (0.3, 120),
):
    A = 2 * (1 + h * np.maximum(0, 1 - f / W) ** 2) * (1 + eta * (-1.0) ** f)
    F = C.template(A, np.ones(n, bool), [(1, 1)] * 3, sm="none")
    gs.append({"name": f"h{h}-W{W}", "A": A, "m0": A / F - 1, "range": 0.06})
L.batch(
    "d02",
    {"line": {"freqfit": "line"}, "p1": {"maxnpieces": 1}, "p7": {}},
    gs,
    seed=8002,
)
