import sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, cand as C, itertools

items = [it for it in C.load("c") if it["kind"] == "line"]
for k, mask, sm in itertools.product((2, 3, 4, 5), ("fresh", "cum"), ("none", "each")):
    agg = {}
    tot = 0
    for it in items:
        F = C.template(
            it["A"], np.ones(len(it["A"]), bool), [(1, 1)] * k, mask=mask, sm=sm
        )
        wv = C.wrong(it, F)
        tot += wv
        b = ".".join(it["name"].split(".")[:2])
        agg[b] = agg.get(b, 0) + wv
    print(f"line x{k} {mask} sm={sm} {tot} {agg}", flush=True)
