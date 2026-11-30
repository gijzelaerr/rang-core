import numpy as np
from casacore import tables as ct

D = "/home/gijs/rang-data/outputs/uhf-gate-20261126/D/1752418159.ms"
t = ct.table(D, ack=False, readonly=True, lockoptions="autonoread")
q = t.query(
    "FIELD_ID==2 && SCAN_NUMBER in [3,5]",
    columns="ROWID() as R, ANTENNA1, ANTENNA2, TIME",
)
rid = q.getcol("R")
assert np.all(np.diff(rid) == 1) or True
out = {"time": q.getcol("TIME"), "a1": q.getcol("ANTENNA1"), "a2": q.getcol("ANTENNA2")}
for tag, v in (
    ("pre", "rang_flag_20261127T155237Z"),
    ("post", "rang_calibrate_20261127T170456Z"),
):
    fv = ct.table(D + ".flagversions/flags." + v, ack=False)
    anys, alls = [], []
    breaks = np.flatnonzero(np.diff(rid) != 1) + 1
    for run in np.split(rid, breaks):
        f = fv.getcol("FLAG", int(run[0]), len(run))
        f = f.reshape(len(run), 256, 16, 4)
        anys.append(f.any(2))
        alls.append(f.all(2))
    fv.close()
    out[tag + "_any"] = np.packbits(np.concatenate(anys))
    out[tag + "_all"] = np.packbits(np.concatenate(alls))
    print(
        tag,
        "post-mean any",
        np.concatenate(anys).mean(),
        "all",
        np.concatenate(alls).mean(),
    )
out["shape"] = np.array([len(rid), 256, 4])
np.savez_compressed("dflags16.npz", **out)
