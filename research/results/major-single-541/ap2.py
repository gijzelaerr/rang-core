# SPDX-License-Identifier: MIT
"""Post hoc (#541): per-aperture model flux, GeMClean against WSClean, for
the runs named SUFFIX (e.g. "" or "-fm"); G4's M2 bound."""
import json, sys, numpy as np
from astropy.io import fits
sfx = sys.argv[1] if len(sys.argv) > 1 else ""
WT = sys.argv[3] if len(sys.argv) > 3 else ""
cat = json.load(open("H6.json"))["components"]
n = 1024; yy, xx = np.mgrid[0:n, 0:n]
for mode in sys.argv[2].split(",") if len(sys.argv) > 2 else ("single", "dual"):
    g = fits.getdata(f"out/P-gem-{mode}{sfx}/img-model.fits").squeeze().astype(float)
    w = fits.getdata(f"out/P-wsc-{mode}{sfx}{WT}/img-model.fits").squeeze().astype(float)
    r = fits.getdata(f"out/P-wsc-{mode}{sfx}{WT}/img-residual.fits").squeeze().astype(float)
    inner = r[n//6:n-n//6, n//6:n-n//6]; s = 1.4826*np.median(np.abs(inner-np.median(inner)))
    h = fits.getheader(f"out/P-wsc-{mode}{sfx}{WT}/img-image.fits"); pix = abs(h["CDELT1"])
    om = np.pi*h["BMAJ"]*h["BMIN"]/(4*np.log(2)*pix*pix)
    fails = []; k = 0; d = []
    for c in cat:
        if c["flux"] < 200*s: continue
        ap = (xx-c["x"])**2+(yy-c["y"])**2 <= 36; k += 1
        fg, fw = g[ap].sum(), w[ap].sum(); b = 0.02*abs(fw)+np.sqrt(2)*3*s*np.sqrt(ap.sum()/om)
        d.append(fg/fw-1)
        if abs(fg-fw) > b: fails.append((round(c["x"]), round(c["y"]), round(fg*1e3, 3), round(fw*1e3, 3), round(b*1e3, 3)))
    d = np.array(d)
    print(mode+sfx, "apertures", k, "fail", len(fails), fails, "G/W-1 p5 %.4f p95 %.4f max|.| %.4f" % (np.percentile(d, 5), np.percentile(d, 95), np.abs(d).max()),
          "model flux G %.5f W %.5f" % (g.sum(), w.sum()))
