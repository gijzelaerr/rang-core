# stop-rule search on cascade tables (8.5; found from d05): adds stops on the count of newly excluded channels
import pickle, sys
import numpy as np

exec(open("rules.py").read().split("rules0 =")[0])


def choose2(t, r):
    if r[0] == "dnex":
        _, m, kmin, kmax, back = r
        nex = t["nex"]
        for k in range(1, kmax):
            if k + 1 >= kmin and nex[k] - nex[k - 1] <= m:
                return k - back
        return kmax - 1
    if r[0] == "fnex":
        _, q, kmin, kmax, back = r
        nex = t["nex"]
        for k in range(1, kmax):
            if k + 1 >= kmin and nex[k] - nex[k - 1] <= q * (256 - nex[k - 1]):
                return k - back
        return kmax - 1
    return pick(t, r)


rules = [("fixed", k) for k in range(1, 8)] + [("conv", k) for k in range(3, 8)]
rules += [
    ("ratio", T, kmin, kmax, b)
    for T in (0.8, 0.85, 0.9, 0.95, 0.98)
    for kmin in (2, 3)
    for kmax in (5, 6, 7)
    for b in (0, 1)
]
rules += [
    ("dnex", m, kmin, kmax, b)
    for m in range(0, 9)
    for kmin in (2, 3, 4)
    for kmax in (5, 6, 7)
    for b in (0, 1)
]
rules += [
    ("fnex", q, kmin, kmax, b)
    for q in (0.005, 0.01, 0.015, 0.02, 0.03, 0.05)
    for kmin in (2, 3, 4)
    for kmax in (5, 6, 7)
    for b in (0, 1)
]
arm = sys.argv[1]
sets = {s: pickle.load(open(f"tab-{s}-{arm}.pkl", "rb")) for s in sys.argv[2:]}
for s, tab in sets.items():
    for t in tab:
        t.setdefault("V", False)
        t["wr"] = list(t["wr"]) + [t["wr"][-1]] * (7 - len(t["wr"]))
res = []
for r in rules:
    row = {
        s: (
            sum(t["wr"][choose2(t, r)] for t in tab if not t["V"]),
            sum(t["wr"][choose2(t, r)] for t in tab if t["V"]),
        )
        for s, tab in sets.items()
    }
    res.append((sum(a for a, b in row.values()), r, row))
res.sort(key=lambda z: z[0])
for z in res[:12]:
    print(arm, z)
for k in range(3, 7):
    print(arm, "fixed", k, [z for z in res if z[1] == ("fixed", k)][0])
