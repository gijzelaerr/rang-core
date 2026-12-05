# full V8c corpus (c01-c12) + d01: wrong cells per set under rang.tfcrop.robust_fit (branch) and V8c's rule
import sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, cand as C
from rang import tfcrop

items = C.load("c", "d01")
agg = {}
for it in items:
    one = np.ones(len(it["A"]), bool)
    Fn = tfcrop.robust_fit(it["A"], one, it["kind"], it["m"])
    Fo = (
        C.template(it["A"], one, [(1, 1)] * 3, sm="none")
        if it["kind"] == "line"
        else C.template(it["A"], one, [(it["m"], 3)] * 3)
    )
    b = ".".join(it["name"].split(".")[:2])
    x = agg.setdefault(b, [0, 0, 0])
    x[0] += C.wrong(it, Fn)
    x[1] += C.wrong(it, Fo)
    x[2] += 1
print(f"{'set':10s} {'groups':>6s} {'V8d ref':>8s} {'V8c rule':>8s}")
for b, (n, o, g) in agg.items():
    print(f"{b:10s} {g:6d} {n:8d} {o:8d}")
print("total", sum(v[0] for v in agg.values()), sum(v[1] for v in agg.values()))
