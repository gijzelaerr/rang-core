# SPDX-License-Identifier: MIT
# caracal-compare-430 R0s: locate the PyBDSF cross-match outlier from the committed
# catalogues (bdsf_ratio's rule: nearest source). Run from R0s/.
import json
from pathlib import Path

import numpy as np


def load(p):
    return json.loads(Path(p).read_text())


def seps(cat, r):
    c = np.cos(np.radians(r["dec"]))
    return [
        float(
            np.hypot(((s["ra"] - r["ra"] + 180) % 360 - 180) * c, s["dec"] - r["dec"])
        )
        * 3600
        for s in cat
    ]


cats = {a: load(f"post/cat-{a}.json") for a in "KQ"}
cats["R"] = load("post-r-single/cat-R.json")
for o in "KQ":
    for r in load(f"post-r-single/flux-R-{o}.json")["rows"]:
        best = {}
        for a in ("R", o):
            s = seps(cats[a], r)
            k = int(np.argmin(s))
            best[a] = (s[k], cats[a][k]["total_flux"])
        rat = best["R"][1] / best[o][1]
        if best["R"][0] < 60 and best[o][0] < 60 and not 0.5 < rat < 2:
            near = {
                a: sorted(
                    (round(d, 1), round(cats[a][i]["total_flux"] * 1e3, 3))
                    for i, d in enumerate(seps(cats[a], r))
                    if d < 40
                )
                for a in ("R", o)
            }
            print(f"{o} ratio {rat:.2f} ra,dec {r['ra']:.5f} {r['dec']:.5f}")
            print(f"  sep R {best['R'][0]:.2f} sep {o} {best[o][0]:.2f} arcsec")
            print(f"  F R {best['R'][1] * 1e3:.3f} F {o} {best[o][1] * 1e3:.3f} mJy")
            print(f"  catalogue sources within 40 arcsec (arcsec, mJy): {near}")
            print(
                f"  aperture F R {r['R']['F'] * 1e3:.2f} {o} {r['O']['F'] * 1e3:.2f} mJy"
            )
