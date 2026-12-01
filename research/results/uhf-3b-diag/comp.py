import sys

import numpy as np

sys.path.insert(0, "/home/gijs/Worktrees/rang/uhf-gate/python")
from rang import core_ms
from rang.formats import caltable

R = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/R"
MS = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/1752418159.ms"
with core_ms.open_table(MS + "/SPECTRAL_WINDOW") as t:
    nu = t.getcol("CHAN_FREQ")[0]


def rd(arm, n):
    return caltable.read(
        f"{R}/rang-run/calibrate/{n}" if arm == "r" else f"{R}/casa/tables/{n}"
    )


def st(x):
    x = np.asarray(x, float).ravel()
    x = x[np.isfinite(x)]
    return (
        f"n {x.size} med {np.median(x):.4g} p95 {np.percentile(x, 95):.4g} max {x.max():.4g}"
        if x.size
        else "n 0"
    )


nref = rd("r", "K").k_reference_frequency(0)


def J(arm, scan_idx, sign, bmode="own"):
    K, G, B = rd(arm, "K"), rd(arm, "G"), rd(arm, "B")

    def rows(t):
        s = np.asarray(t.column("SCAN_NUMBER"))
        u = np.unique(s)
        return s == u[min(scan_idx, len(u) - 1)]

    k = K.params[rows(K), 0, :].real.astype(float)  # (ant, pol) ns
    g = G.params[rows(G), 0, :].astype(complex)  # (ant, pol)
    b = B.params[rows(B)].astype(complex)  # (ant, chan, pol)
    fb = B.flags[rows(B)] | G.flags[rows(G)][:, 0, :][:, None, :]
    kph = np.exp(sign * 2j * np.pi * k[:, None, :] * (nu[None, :, None] - nref) * 1e-9)
    return kph * g[:, None, :] * b, fb, k


nant = 63
iu = np.triu_indices(nant, 1)
for sign in (+1, -1):
    for s in (0, 1):
        jr, fr, kr = J("r", s, sign)
        jc, fc, kc = J("c", s, sign)
        r = jr / jc
        f = fr | fc
        comp = np.abs(r[iu[0]] * np.conj(r[iu[1]]) - 1)
        cf = f[iu[0]] | f[iu[1]]
        print(f"sign {sign:+d} scan {s}: composite rel {st(comp[~cf])}")
        if sign == +1:
            # decompose per-antenna ratio phase: fit linear in nu
            ph = np.angle(r)
            amp = np.abs(r)
            # amplitude part and phase part of composite
            ca = np.abs(amp[iu[0]] * amp[iu[1]] - 1)
            cp = np.abs(np.exp(1j * (ph[iu[0]] - ph[iu[1]])) - 1)
            print(
                f"   amp-only composite {st(ca[~cf])}   phase-only composite {st(cp[~cf])}"
            )
            # fit delay per antenna/pol to ratio phase over unflagged chans
            x = (nu - nref) * 1e-9
            res = np.full_like(ph, np.nan)
            slopes = np.zeros((nant, 2))
            for a in range(nant):
                for p in range(2):
                    m = ~f[a, :, p]
                    if m.sum() < 10:
                        continue
                    pu = np.unwrap(ph[a, m, p])
                    A = np.vstack([x[m], np.ones(m.sum())]).T
                    c, *_ = np.linalg.lstsq(A, pu, rcond=None)
                    slopes[a, p] = c[0] / (2 * np.pi)
                    res[a, m, p] = pu - A @ c
            dk = kr - kc
            print(
                f"   ratio-phase slope (ns) per ant: {st(np.abs(slopes))}; slope + (Kr-Kc) : {st(np.abs(slopes + dk))}; slope - (Kr-Kc): {st(np.abs(slopes - dk))}"
            )
            print(
                f"   residual phase after linear fit (deg): {st(np.degrees(np.abs(res)))}"
            )
            # composite after removing the linear part (i.e. if each antenna's ratio were only const+delay)
            rr = amp * np.exp(1j * np.nan_to_num(res))
            cr = np.abs(rr[iu[0]] * np.conj(rr[iu[1]]) - 1)
            print(
                f"   composite of ratio with per-antenna delay+phase removed: {st(cr[~cf])}"
            )
            # by band
            for lo, hi in [
                (544, 580),
                (580, 900),
                (900, 931),
                (931, 960),
                (960, 1050),
                (1050, 1088),
            ]:
                m = (nu >= lo * 1e6) & (nu < hi * 1e6)
                print(f"     band {lo}-{hi}: composite {st(comp[:, m][~cf[:, m]])}")
            # worst antennas: median composite on baselines containing antenna
            per = []
            for a in range(nant):
                sel = (iu[0] == a) | (iu[1] == a)
                v = comp[sel][~cf[sel]]
                per.append((float(np.median(v)) if v.size else np.nan, a))
            per.sort(reverse=True)
            print(
                "   worst antennas (median composite on their baselines):",
                [(round(v, 4), a) for v, a in per[:8]],
                "best",
                [(round(v, 4), a) for v, a in per[-3:]],
            )
