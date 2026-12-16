import numpy as np, shutil
from casatasks import initweights, applycal
from casatools import table

tb = table()
for val in (0.0, -1.0):
    name = f"z{int(val)}.ms"
    shutil.rmtree(name, ignore_errors=True)
    shutil.copytree("in.ms", name)
    tb.open(name, nomodify=False)
    for c in ("SIGMA", "SIGMA_SPECTRUM"):
        v = tb.getcol(c)
        v[np.isinf(v)] = val
        tb.putcol(c, v)
    tb.close()
    shutil.copytree(name, name + ".iw")
    initweights(vis=name + ".iw", wtmode="sigma", dowtsp=True)
    tb.open(name + ".iw")
    w = tb.getcol("WEIGHT")
    ws = tb.getcol("WEIGHT_SPECTRUM")
    tb.close()
    print(
        "sigma",
        val,
        "initweights sigma: WEIGHT r1",
        w[:, 1].tolist(),
        "r2",
        w[:, 2].tolist(),
        "WS nonfinite",
        int((~np.isfinite(ws)).sum()),
    )
    applycal(vis=name, gaintable=["g.tb"], calwt=True)
    tb.open(name)
    w = tb.getcol("WEIGHT")
    ws = tb.getcol("WEIGHT_SPECTRUM")
    tb.close()
    print(
        "sigma",
        val,
        "applycal calwt: WEIGHT r1",
        w[:, 1].tolist(),
        "r2",
        w[:, 2].tolist(),
        "WS nonfinite",
        int((~np.isfinite(ws)).sum()),
        "WS r0 ch3",
        ws[:, 3, 0].tolist(),
    )
