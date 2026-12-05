import sys

sys.path.insert(0, "D:/rang/outputs/tfcrop-8-20261205")
import numpy as np, lib8d as L

tt, ro = L.tt, L.ro
np.set_printoptions(precision=2, linewidth=260, suppress=True)
n = 256
x = np.linspace(-1, 1, n)
Bs = {"cubB": 2 - 0.5 * x + 0.6 * x**2 - 0.3 * x**3, "x3": 2 + 0.8 * x**3}
tt.OPTS.update(overlap=1, sd_scope="global")
for arm, m in (("p7", 7), ("p1", 1)):
    tt.OPTS["sched_full"] = {m: [(m, 3)] * 3}
    for name, a, fl in L.groups("d01", arm):
        nm, eta = name.split("-")
        eta = float(eta)
        B = Bs[nm]
        F, lo, hi, bad = ro.invert(a, fl, 3.0)
        A = a.mean(axis=(0, 1))
        Fp = tt.template(
            A, np.ones(n, bool), "poly", m, rule="full", clip=2.0, stop=0.0, nstages=3
        )
        sl = slice(0, 14) if nm == "cubB" else slice(242, 256)
        print(
            f"{arm} {name:12s} crossed {bad} wrong(model) {L.wrong(a, fl, Fp):6d} | (F/B-1)/eta {((F / B - 1) / eta)[sl]} | w/eta {np.median((hi - lo) / B) / eta:.3f} | model {((Fp / B - 1) / eta)[sl]}"
        )
