import sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, cand as C, itertools

sel = sys.argv[1].split(",")
items = [it for it in C.load("c", "d01") if ".".join(it["name"].split(".")[:2]) in sel]


def run(label, sched_fn, **kw):
    agg = {}
    tot = 0
    for it in items:
        F = C.template(it["A"], np.ones(len(it["A"]), bool), sched_fn(it["m"]), **kw)
        wv = C.wrong(it, F)
        tot += wv
        b = ".".join(it["name"].split(".")[:2])
        agg[b] = agg.get(b, 0) + wv
    print(
        f"{label:40s} {tot:7d} " + " ".join(f"{k}:{v}" for k, v in agg.items()),
        flush=True,
    )


for degs in (
    [2, 3, 3],
    [2, 3, 3, 3],
    [2, 3, 3, 3, 3],
    [2, 2, 3],
    [2, 2, 3, 3],
    [2, 3],
    [1, 2, 3, 3],
    [0, 2, 3, 3],
    [2, 3, 3, 3, 3, 3],
):
    for stop in (None, 0.1):
        run(
            f"{degs} stop={stop}",
            lambda m, d=degs: [(m, k) for k in d],
            mask="cum",
            stop=stop,
        )
