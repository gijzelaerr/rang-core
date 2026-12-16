import numpy as np, shutil, json
from casatasks import mstransform, statwt, initweights, split
from casatools import table

tb = table()


def prep(name):
    shutil.rmtree(name, ignore_errors=True)
    shutil.copytree("s.ms", name)
    tb.open(name, nomodify=False)
    ws = tb.getcol("WEIGHT_SPECTRUM").astype(np.float32)  # (corr, chan, row)
    ws[:] = 4.0
    ws[:, 3, 0] = 0.0  # row 0: channel 3 all corrs zero
    ws[:, :, 1] = 0.0  # row 1: every cell zero
    ws[1:3, :, 2] = 0.0  # row 2: cross hands zero
    ws[:, 2:4, 3] = 0.0  # row 3: channels 2,3 zero (a chanbin-2 bin)
    if "SIGMA_SPECTRUM" not in tb.colnames():
        from casatools import table as T

        desc = tb.getcoldesc("WEIGHT_SPECTRUM")
        desc["comment"] = ""
        tb.addcols({"SIGMA_SPECTRUM": desc})
    with np.errstate(divide="ignore"):
        tb.putcol("WEIGHT_SPECTRUM", ws)
        tb.putcol("SIGMA_SPECTRUM", ws**-0.5)
        w = ws.mean(axis=1)
        tb.putcol("WEIGHT", w)
        tb.putcol("SIGMA", w**-0.5)
    tb.close()


def show(name, label, rows=(0, 1, 2, 3)):
    tb.open(name)
    out = {}
    for c in ("WEIGHT", "SIGMA", "WEIGHT_SPECTRUM", "SIGMA_SPECTRUM", "FLAG"):
        if c in tb.colnames():
            try:
                v = tb.getcol(c, 0, 4)
            except Exception as e:
                out[c] = str(e)
                continue
            out[c] = {r: np.asarray(v[..., r]).tolist() for r in rows}
    tb.close()
    print("=====", label)
    for c, v in out.items():
        print(c, json.dumps(v)[:600])


prep("in.ms")
show("in.ms", "input (ingest-like, inf)")
shutil.rmtree("ca.ms", ignore_errors=True)
mstransform(
    vis="in.ms", outputvis="ca.ms", datacolumn="data", chanaverage=True, chanbin=2
)
show("ca.ms", "mstransform chanbin 2")
shutil.rmtree("cp.ms", ignore_errors=True)
mstransform(vis="in.ms", outputvis="cp.ms", datacolumn="data")
show("cp.ms", "mstransform no average")
shutil.rmtree("sp.ms", ignore_errors=True)
split(vis="in.ms", outputvis="sp.ms", datacolumn="data")
show("sp.ms", "split no average")
prep("sw.ms")
statwt(vis="sw.ms", datacolumn="data")
show("sw.ms", "statwt")
prep("iw.ms")
initweights(vis="iw.ms", wtmode="sigma", dowtsp=True)
show("iw.ms", "initweights sigma dowtsp")
prep("iw2.ms")
initweights(vis="iw2.ms", wtmode="weight", dowtsp=True)
show("iw2.ms", "initweights weight dowtsp")
