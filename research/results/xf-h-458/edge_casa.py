# SPDX-License-Identifier: MIT
import shutil
import sys
from pathlib import Path

import casatasks
import casatools
import numpy as np

work = Path(sys.argv[1])
vis = str(work / "work.ms")
out = Path(sys.argv[2])
out.mkdir(exist_ok=True)
tb = casatools.table()
tb.open(vis)
tmax = tb.getcol("TIME").max()
tmin = tb.getcol("TIME").min()
tb.close()
rng = np.random.default_rng(458)
for name, src in (("G", "truth.G"), ("B", "truth.B")):
    dst = out / f"edge.{name}"
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(work / src, dst)
    tb.open(str(dst), nomodify=False)
    t = tb.getcol("TIME")
    a = tb.getcol("ANTENNA1")
    ut = np.unique(t)
    keep_t = ut[:2] if len(ut) >= 2 else ut
    rows = np.flatnonzero(np.isin(t, keep_t))
    drop = np.setdiff1d(np.arange(tb.nrows()), rows)
    if len(drop):
        tb.removerows(drop.tolist())
    t = tb.getcol("TIME")
    c = tb.getcol("CPARAM")
    if len(np.unique(t)) == 1:  # one slot: duplicate as a second, later slot
        n = tb.nrows()
        tb.addrows(n)
        for col in tb.colnames():
            try:
                v = tb.getcol(col, 0, n)
                tb.putcol(col, v, n, n)
            except RuntimeError:  # column absent in this table
                continue
        t = tb.getcol("TIME")
        c = tb.getcol("CPARAM")
        t[n:] = t[:n] + 600.0
    first = t == t.min()
    # both slots after the data, 900 s and 1500 s past its end; distinct values
    t = np.where(first, tmax + 900.0, tmax + 1500.0)
    pert = (1 + 0.1 * rng.standard_normal(c.shape)) * np.exp(
        1j * 0.3 * rng.standard_normal(c.shape)
    )
    c = np.where(first[None, None, :], c, c * pert).astype(np.complex64)
    tb.putcol("TIME", t)
    tb.putcol("CPARAM", c)
    tb.close()
casatasks.clearcal(vis=vis, field="1")
casatasks.applycal(
    vis=vis,
    field="1",
    gaintable=[str(out / "edge.G"), str(out / "edge.B")],
    interp=["linear", "linear"],
    calwt=[False, False],
    parang=False,
    applymode="calflag",
    flagbackup=False,
)
tb.open(vis)
q = tb.query("FIELD_ID==1")
fl = tb.getcol("FLAG")
np.savez(
    out / "casa_edge.npz",
    cd=np.transpose(q.getcol("CORRECTED_DATA"), (2, 1, 0)),
    d=np.transpose(q.getcol("DATA"), (2, 1, 0)),
    fl=np.transpose(q.getcol("FLAG"), (2, 1, 0)),
    t=q.getcol("TIME"),
    a1=q.getcol("ANTENNA1"),
    a2=q.getcol("ANTENNA2"),
)
q.close()
tb.close()
print("tmin tmax", tmin, tmax)
