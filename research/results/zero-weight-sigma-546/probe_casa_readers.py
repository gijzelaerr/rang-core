import numpy as np, shutil
from casatasks import gaincal, applycal, tclean
from casatools import table

tb = table()
shutil.rmtree("g.tb", ignore_errors=True)
gaincal(
    vis="in.ms",
    caltable="g.tb",
    solint="600s",
    refant="0",
    calmode="ap",
    minsnr=0,
    minblperant=2,
)
tb.open("g.tb")
p = tb.getcol("CPARAM")
f = tb.getcol("FLAG")
tb.close()
print("gain nonfinite", (~np.isfinite(p)).sum(), "flagged", f.sum(), "of", f.size)
applycal(vis="in.ms", gaintable=["g.tb"], calwt=True)
tb.open("in.ms")
for c in ("WEIGHT", "SIGMA", "WEIGHT_SPECTRUM", "SIGMA_SPECTRUM", "CORRECTED_DATA"):
    v = tb.getcol(c)
    print(
        c,
        "nan",
        int(np.isnan(v).sum()),
        "inf",
        int(np.isinf(v).sum()),
        "rows0-3:",
        np.asarray(v[..., :4]).reshape(-1)[:0],
    )
print(
    "SIGMA r1,r2",
    tb.getcol("SIGMA")[:, 1:3].T.tolist(),
    "WEIGHT r1,r2",
    tb.getcol("WEIGHT")[:, 1:3].T.tolist(),
)
tb.close()
for f in (
    "img.image",
    "img.psf",
    "img.residual",
    "img.model",
    "img.pb",
    "img.sumwt",
    "img.weight",
):
    shutil.rmtree(f, ignore_errors=True)
tclean(
    vis="in.ms",
    imagename="img",
    imsize=64,
    cell="3arcsec",
    niter=0,
    datacolumn="corrected",
)
from casatools import image

ia = image()
ia.open("img.image")
d = ia.getchunk()
ia.close()
print("tclean image finite", np.isfinite(d).all(), float(np.abs(d).max()))
