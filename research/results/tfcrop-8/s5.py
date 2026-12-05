import sys, json

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, cand as C

sel = sys.argv[1].split(",")
items = [it for it in C.load("c", "d01") if ".".join(it["name"].split(".")[:2]) in sel]
names = {}
for b in set(s.split(".")[0] for s in sel):
    import glob

    for f in glob.glob(f"D:/rang/outputs/v8c-tfcrop-20261116/probes/{b}/spec*.json"):
        sp = json.load(open(f))
        names[(b, f.split("spec-")[-1][:-5])] = [g["name"] for g in sp["groups"]]
for it in items:
    F = C.template(
        it["A"],
        np.ones(len(it["A"]), bool),
        [(it["m"], 2), (it["m"], 3), (it["m"], 3)],
        mask="cum",
    )
    b, arm, gi = it["name"].split(".")
    nm = names.get((b, arm), names.get((b, "p7"), ["?"] * 9))
    print(it["name"], nm[int(gi)] if int(gi) < len(nm) else "?", C.wrong(it, F))
