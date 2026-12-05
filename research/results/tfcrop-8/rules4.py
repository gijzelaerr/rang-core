# stop rules on sigma over all channels or on the change of the fit itself (8.5; found from d05)
import pickle, sys
import numpy as np

arm = sys.argv[1]
sets = {s: pickle.load(open(f"tab2-{s}-{arm}.pkl", "rb")) for s in sys.argv[2:]}


def stat(t, k, kind):
    r = t["r"][k].astype(float)
    if kind == "sall":
        return float(np.sqrt(np.mean(r**2)))
    if kind == "skept":
        return t["sd"][k]
    if kind == "mabs":
        return float(np.mean(np.abs(r)))
    if (
        kind == "dF"
    ):  # change of the fit between k-1 and k, relative to the kept sd at k-1
        return (
            float(
                np.sqrt(np.mean((t["r"][k] - t["r"][k - 1]).astype(float) ** 2))
                / t["sd"][k - 1]
            )
            if k
            else 1e9
        )


def choose(t, rule):
    kind, T, kmin, kmax, back = rule
    for k in range(1, kmax):
        if k + 1 < kmin:
            continue
        if kind == "dF":
            if stat(t, k, "dF") < T:
                return k - back
        else:
            a, b = stat(t, k - 1, kind), stat(t, k, kind)
            if abs(a - b) < T * a:
                return k - back
    return kmax - 1


res = []
for kind, Ts in (
    ("sall", (0.01, 0.02, 0.05, 0.1, 0.15, 0.2, 0.3)),
    ("skept", (0.01, 0.02, 0.05, 0.1, 0.15, 0.2, 0.3)),
    ("mabs", (0.01, 0.02, 0.05, 0.1, 0.15, 0.2, 0.3)),
    ("dF", (0.05, 0.1, 0.2, 0.3, 0.5, 0.7, 1.0, 1.5)),
):
    for T in Ts:
        for kmin in (2, 3, 4):
            for kmax in (5, 6, 7):
                for back in (0, 1):
                    r = (kind, T, kmin, kmax, back)
                    row = {
                        s: sum(t["wr"][choose(t, r)] for t in tab if not t["V"])
                        for s, tab in sets.items()
                    }
                    res.append((sum(row.values()), r, row))
res.sort(key=lambda z: z[0])
for z in res[:10]:
    print(arm, z)
