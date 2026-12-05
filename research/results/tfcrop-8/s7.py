import sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, cand as C

sel = sys.argv[1].split(",")
items = [it for it in C.load("c", "d01") if ".".join(it["name"].split(".")[:2]) in sel]


def run(label, **kw):
    agg = {}
    tot = 0
    for it in items:
        F = C.template(
            it["A"],
            np.ones(len(it["A"]), bool),
            [(it["m"], 2), (it["m"], 3), (it["m"], 3)],
            mask="cum",
            **kw,
        )
        wv = C.wrong(it, F)
        tot += wv
        b = ".".join(it["name"].split(".")[:2])
        agg[b] = agg.get(b, 0) + wv
    print(
        f"{label:30s} {tot:7d} " + " ".join(f"{k}:{v}" for k, v in agg.items()),
        flush=True,
    )


run("base")
for nc in (2, 2.5, 3, 4, 6):
    run(f"negclip {nc}", negclip=nc)
run("sigma all", sigma="all")
run("resid P", resid="P")
run("sm last", sm="last")
