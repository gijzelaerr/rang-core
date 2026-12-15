"""#533 note section 11: per-iteration rates of the three phase steps on the 6-antenna unit-test
fixture (noise 5), NumPy models of the kernels, against the spectral radius of each step's
iteration matrix at its fixed point (referencing to antenna 0 included). Prints per interval
(iterations to 1e-7, leading eigenvalue, observed rate over the last 10 steps, H min/max)."""

import pathlib
import sys
import tempfile

import numpy as np

sys.path.insert(
    0, str(__import__("pathlib").Path(__file__).resolve().parents[3] / "tests")
)
from rang import core_ms
from test_c5_selfcal import NANT, make_ms

d = pathlib.Path(tempfile.mkdtemp())
ms, g, rb = make_ms(d / "x.ms", "pa", noise=5.0)
with core_ms.open_table(ms) as t:
    D0 = np.asarray(t.getcol("DATA"))[..., 0]
    M0 = np.asarray(t.getcol("MODEL_TRUE"))[..., 0]
    A1 = np.asarray(t.getcol("ANTENNA1"))
    A2 = np.asarray(t.getcol("ANTENNA2"))
N = NANT


def lap(a, a1, a2):
    H = np.zeros((N, N))
    for k, (p, q) in enumerate(zip(a1, a2)):
        H[p, p] += a[k]
        H[q, q] += a[k]
        H[p, q] -= a[k]
        H[q, p] -= a[k]
    return H


for b in range(4):
    sel = rb == b
    D, M, a1, a2 = D0[sel], M0[sel], A1[sel], A2[sel]
    res = {}
    for kind in ("qc", "ls", "full"):
        phi = np.zeros(N)
        hist = []
        for it in range(2000):
            v = np.exp(1j * (phi[a1] - phi[a2]))[:, None] * M
            if kind == "qc":
                num = np.imag(D / v * np.abs(v) / np.abs(D)).sum(1)
                den = np.ones(len(a1)) * M.shape[1]
            else:
                num = np.imag(np.conj(v) * (D - v)).sum(1)
                den = (np.abs(v) ** 2).sum(1)
            jr = np.zeros(N)
            np.add.at(jr, a1, num)
            np.add.at(jr, a2, -num)
            if kind == "full":
                L = lap(den, a1, a2)[1:, 1:]
                step = np.zeros(N)
                step[1:] = np.linalg.solve(L, jr[1:])
            else:
                jj = np.zeros(N)
                np.add.at(jj, a1, den)
                np.add.at(jj, a2, den)
                step = jr / jj
            new = phi + step
            new -= new[0]
            hist.append(np.abs(new - phi).max())
            phi = new
            if hist[-1] < 1e-7:
                break
        # predicted rate at fixed point
        v = np.exp(1j * (phi[a1] - phi[a2]))[:, None] * M
        if kind == "qc":
            r = np.angle(D / v)
            Ht = lap(np.cos(r).sum(1), a1, a2)
            dg = np.zeros(N)
            np.add.at(dg, a1, M.shape[1])
            np.add.at(dg, a2, M.shape[1])
            Jm = np.eye(N) - Ht / dg[:, None]
        else:
            Ht = lap(np.real(np.conj(v) * D).sum(1), a1, a2)
            den = (np.abs(v) ** 2).sum(1)
            if kind == "ls":
                dg = np.zeros(N)
                np.add.at(dg, a1, den)
                np.add.at(dg, a2, den)
                Jm = np.eye(N) - Ht / dg[:, None]
            else:
                L = lap(den, a1, a2)
                Jm = np.zeros((N, N))
                Jm[1:, 1:] = np.eye(N - 1) - np.linalg.solve(L[1:, 1:], Ht[1:, 1:])
        Jm = (Jm[1:, 1:] - Jm[0:1, 1:]) if kind != "full" else Jm[1:, 1:]
        ev = np.linalg.eigvals(Jm)
        rho = max(abs(ev))
        lead = ev[np.argmax(abs(ev))]
        Hev = np.linalg.eigvalsh(Ht[1:, 1:])
        obs = (hist[-1] / hist[-11]) ** 0.1 if len(hist) > 11 else float("nan")
        res[kind] = (
            len(hist),
            np.round(lead, 3),
            round(obs, 3),
            "Hmin/Hmax %.3f" % (Hev.min() / Hev.max()),
        )
    print("bin", b, res)
