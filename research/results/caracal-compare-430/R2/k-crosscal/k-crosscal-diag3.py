# Read-only (caracal-compare-430, 2026-12-18): per-step flag state of J1939-6342 in K's
# R2 cal MS, and a model of CASA flagdata's extend agent as the primary's tfcrop step ran it
# (extendpols, growfreq 80 as its log prints, growtime 50 over the one scan), applied to the
# flags entering that step (crosscal_before plus round 0's calflag from B0, G0, K0).
# usage: python k-crosscal-diag3.py CAL_MS CALTABLE_DIR OUT_JSON
import json
import sys

import casacore.tables as T
import numpy as np

ms, ctd, out = sys.argv[1:4]
pre = ctd + "/mypipelinerun-1735268787-1gc1_primary."
names = list(T.table(ms + "/ANTENNA", ack=False).getcol("NAME"))
pos = T.table(ms + "/ANTENNA", ack=False).getcol("POSITION")
na = len(names)
t = T.table(ms, ack=False)
fn = list(T.table(ms + "/FIELD", ack=False).getcol("NAME"))
fid, a1, a2 = t.getcol("FIELD_ID"), t.getcol("ANTENNA1"), t.getcol("ANTENNA2")
sel = np.where((fid == fn.index("J1939-6342")) & (a1 != a2))[0]
lo, hi = sel[0], sel[-1] + 1
A1, A2 = a1[sel], a2[sel]
tim = t.getcol("TIME", startrow=lo, nrow=hi - lo)[sel - lo]
blen = np.linalg.norm(pos[A1] - pos[A2], axis=1)
d0 = np.linalg.norm(pos - pos[0], axis=1)
short = blen < 1000.0
ref = (A1 == 0) | (A2 == 0)
oth = np.where(A1 == 0, A2, A1)


def chanflags(ver):
    f = T.table(ms + ".flagversions/flags." + ver, ack=False).getcol(
        "FLAG", startrow=lo, nrow=hi - lo
    )[sel - lo]
    return f.any(axis=2)  # extendpols: any correlation


def ant_frac(fr, mask=None):
    m = np.ones(len(fr), bool) if mask is None else mask
    s, c = np.zeros(na), np.zeros(na)
    np.add.at(s, A1[m], fr[m])
    np.add.at(s, A2[m], fr[m])
    np.add.at(c, A1[m], 1)
    np.add.at(c, A2[m], 1)
    return np.where(c > 0, s / np.maximum(c, 1), np.nan)


def refbl(F):  # unflagged share of each antenna's baseline to m000
    u = 1 - F[ref].mean(axis=1)
    r = np.full(na, np.nan)
    for i in range(na):
        k = oth[ref] == i
        if k.any():
            r[i] = u[k].mean()
    return r


def caltab_flags(name):
    c = T.table(pre + name, ack=False)
    return c.getcol("ANTENNA1"), c.getcol("FLAG")


res = {"names": names, "dist_m000_m": d0.round(1).tolist(), "steps": {}}
for ver in [
    "caracal_legacy",
    "mypipelinerun_flag_before",
    "mypipelinerun_flag_after",
    "mypipelinerun_crosscal_before",
    "mypipelinerun_crosscal_after",
]:
    F = chanflags(ver)
    fr = F.mean(axis=1)
    res["steps"][ver] = {
        "total": float(fr.mean()),
        "short_bl": float(fr[short].mean()),
        "long_bl": float(fr[~short].mean()),
        "per_ant": ant_frac(fr).round(3).tolist(),
        "refbl_unflagged": refbl(F).round(3).tolist(),
    }
    print(
        ver,
        round(fr.mean(), 4),
        "short",
        round(fr[short].mean(), 4),
        "long",
        round(fr[~short].mean(), 4),
        flush=True,
    )
    if ver == "mypipelinerun_crosscal_before":
        Fb = F.copy()
    if ver == "mypipelinerun_flag_after":
        Fa = F.copy()
# round 0's calflag: B0 per antenna and channel, K0 and G0 per antenna
fl = np.zeros((na, Fb.shape[1]), bool)
for name in ("B0", "K0", "G0"):
    ant, f = caltab_flags(name)
    fa = f.any(axis=2)  # (row, chan)
    for i in range(na):
        k = ant == i
        if k.any():
            fl[i] |= fa[k].all(axis=0) if fa.shape[1] > 1 else fa[k].all()
r0 = Fb | fl[A1] | fl[A2]
print("after round-0 calflag", round(r0.mean(), 4), "(applycal Out 0.7833)")
res["steps"]["round0_calflag"] = {
    "total": float(r0.mean()),
    "per_ant": ant_frac(r0.mean(axis=1)).round(3).tolist(),
    "refbl_unflagged": refbl(r0).round(3).tolist(),
}
# K1's flagged antennas
ant, f = caltab_flags("K1")
k1 = sorted({names[i] for i in range(na) if (ant == i).any() and f[ant == i].all()})
res["K1_flagged"] = k1
# extend-agent model, without tfcrop's own new flags (a lower bound on that step)
for gf in (0.5, 0.8):
    E = r0.copy()
    E[E.mean(axis=1) > gf] = True  # growfreq
    for b in np.unique(
        A1 * na + A2
    ):  # growtime over the scan, per baseline and channel
        k = np.where(A1 * na + A2 == b)[0]
        E[k[:, None], np.where(E[k].mean(axis=0) > 0.5)[0][None, :]] = True
    u = refbl(E)
    dead = sorted(
        names[i] for i in range(na) if i != 0 and not np.isnan(u[i]) and u[i] == 0
    )
    bs = np.zeros((na, na))
    np.add.at(bs, (A1, A2), 1 - E.mean(axis=1))
    bs = bs + bs.T
    live = (bs > 0).sum(axis=1)
    # every candidate refant: antennas whose baseline to it keeps no unflagged sample
    nb = np.zeros((na, na))
    np.add.at(nb, (A1, A2), 1)
    nb = nb + nb.T
    if gf == 0.8:
        E80 = E.copy()
    lost = {
        names[r]: int(np.sum((bs[r] == 0) & (nb[r] > 0)))
        for r in range(na)
        if nb[r].sum() > 0
    }
    key = f"extend_growfreq{int(gf * 100)}"
    res["steps"][key] = {
        "total": float(E.mean()),
        "short_bl": float(E.mean(axis=1)[short].mean()),
        "long_bl": float(E.mean(axis=1)[~short].mean()),
        "per_ant": ant_frac(E.mean(axis=1)).round(3).tolist(),
        "refbl_unflagged": u.round(3).tolist(),
        "baselines_with_data": live.tolist(),
        "refbl_dead": dead,
        "equals_K1": dead == k1,
        "missing_vs_K1": sorted(set(k1) - set(dead)),
        "extra_vs_K1": sorted(set(dead) - set(k1)),
        "lost_per_refant": lost,
    }
    print(
        key,
        "antennas lost per refant:",
        " ".join(f"{k}:{v}" for k, v in lost.items()),
        flush=True,
    )
    print(
        key,
        "total",
        round(E.mean(), 4),
        "(applycal In before K1: 0.855)",
        "refbl dead",
        len(dead),
        "equals K1",
        dead == k1,
        "missing",
        sorted(set(k1) - set(dead)),
        "extra",
        sorted(set(dead) - set(k1)),
        flush=True,
    )
print("K1 flagged", len(k1), k1)
print("within 1 km of m000:", sorted(names[i] for i in range(1, na) if d0[i] < 1000))
# contributions on m000's baselines: input, flag_spw, static mask (diag4), then AOFlagger and
# autocorr (flag_after), round 0's calflag and the extend model
import importlib.util
import os

spec = importlib.util.spec_from_file_location(
    "d4",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "k-crosscal-diag4.py"),
)
d4 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(d4)
mask_npy = os.path.join(
    os.path.dirname(os.path.abspath(ms)), "..", "input", "meerkat.rfimask.npy"
)
_, sel4 = d4.contrib(ms, "J1939-6342", mask_npy, "caracal_legacy")
ix = np.searchsorted(sel, sel4)
assert np.array_equal(sel[ix], sel4)
r4, _ = d4.contrib(
    ms,
    "J1939-6342",
    mask_npy,
    "caracal_legacy",
    extra={"flag_after": Fa[ix], "round0_calflag": r0[ix], "extend80_model": E80[ix]},
)
res["m000_baselines"] = r4
print(
    "channel counts",
    r4["channel_counts"],
    "spw",
    r4["spw_chans"],
    "mask",
    r4["mask_chans"],
)
print(
    "per m000 baseline: [flagged share, share of integrations >80 %]: input, +spw, +mask, flag_after, round0, extend80"
)
for a, v in r4["per_ant"].items():
    print(
        " ",
        a,
        v["uvdist_median_m"],
        v["short_row_share"],
        v["input"],
        v["input+spw"],
        v["input+spw+mask"],
        v["flag_after"],
        v["round0_calflag"],
        v["extend80_model"],
        "K1-flagged" if a in k1 else "kept",
        flush=True,
    )
with open(out, "w") as fh:
    json.dump(res, fh)
