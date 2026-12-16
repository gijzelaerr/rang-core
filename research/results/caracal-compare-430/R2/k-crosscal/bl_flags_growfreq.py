# Read-only: per-baseline flag state of the bandpass calibrator entering and leaving K's crosscal (R2).
import sys

import casacore.tables as T
import numpy as np

ms = sys.argv[1]
t = T.table(ms, ack=False)
names = T.table(ms + "/ANTENNA", ack=False).getcol("NAME")
fid = t.getcol("FIELD_ID")
a1 = t.getcol("ANTENNA1")
a2 = t.getcol("ANTENNA2")
fn = T.table(ms + "/FIELD", ack=False).getcol("NAME")
bp = fn.index("J1939-6342")
sel = np.where((fid == bp) & (a1 != a2))[0]
out = {}
for ver in sys.argv[2:]:
    fv = T.table(ms + ".flagversions/flags." + ver, ack=False)
    fr = np.empty(len(sel))
    n = 0
    for s in range(0, len(sel), 20000):
        rows = sel[s : s + 20000]
        lo, hi = rows[0], rows[-1] + 1
        f = fv.getcol("FLAG", startrow=lo, nrow=hi - lo)[rows - lo, :, 0]
        fr[s : s + len(rows)] = f.mean(axis=1)
    A1, A2 = a1[sel], a2[sel]
    nb = len(names)
    tot = np.zeros((nb, nb))
    full = np.zeros((nb, nb))
    over = np.zeros((nb, nb))
    cnt = np.zeros((nb, nb))
    np.add.at(cnt, (A1, A2), 1)
    np.add.at(tot, (A1, A2), fr)
    np.add.at(full, (A1, A2), fr > 0.9999)
    np.add.at(over, (A1, A2), fr > 0.5)
    m = cnt > 0
    frac = np.where(m, tot / np.maximum(cnt, 1), np.nan)
    fulls = np.where(m, full / np.maximum(cnt, 1), np.nan)
    overs = np.where(m, over / np.maximum(cnt, 1), np.nan)
    sym = lambda x: np.where(np.isnan(x), x.T, x)
    frac, fulls, overs = sym(frac), sym(fulls), sym(overs)
    dead_bl = fulls > 0.9999
    live = np.array([np.nansum(~dead_bl[i] & ~np.isnan(frac[i])) for i in range(nb)])
    print(
        ver,
        "bpcal flag",
        round(np.nanmean(frac), 3),
        "baselines wholly flagged",
        int(np.nansum(dead_bl) / 2),
        "of",
        int(np.sum(~np.isnan(frac)) / 2),
        "baseline-times >50% channels flagged",
        round(np.nanmean(overs), 3),
    )
    print(
        " antennas with <4 live baselines:",
        [names[i] for i in range(nb) if live[i] < 4],
    )
    surv = np.zeros((nb, nb))
    np.add.at(surv, (A1, A2), np.where(fr <= 0.5, 1 - fr, 0.0))
    surv = sym(np.where(m, surv / np.maximum(cnt, 1), np.nan))
    for thr in (0.001, 0.01):
        lv = np.array([np.nansum(surv[i] > thr) for i in range(nb)])
        print(
            f" growfreq-50 only: unflagged share left; antennas with <4 baselines keeping >{thr}:",
            len([1 for i in range(nb) if lv[i] < 4]),
            [names[i] for i in range(nb) if lv[i] < 4],
        )
    print(
        " per-ant data left after growfreq-50 only (x1e3):",
        " ".join(f"{names[i]}:{1e3 * np.nanmean(surv[i]):.1f}" for i in range(nb)),
    )
    print(
        " per-ant mean frac / share of times >50%:",
        " ".join(
            f"{names[i]}:{np.nanmean(frac[i]):.2f}/{np.nanmean(overs[i]):.2f}/{live[i]}"
            for i in range(nb)
        ),
    )
    out[ver] = {
        "frac": np.nanmean(frac, axis=1).tolist(),
        "over50": np.nanmean(overs, axis=1).tolist(),
        "live": live.tolist(),
    }
# json.dump(dict(names=list(names), **out), open(sys.argv[0].replace(".py", ".json"), "w"))
