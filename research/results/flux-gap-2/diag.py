# SPDX-License-Identifier: MIT
"""flux-gap-2 diagnostics (research/flux-gap-65.md, follow-up 2; post hoc).

    python diag.py profiles OUT.json SOURCES.json NAME=PRE [NAME=PRE ...]

For every image prefix (PRE-MFS-{image,residual,dirty,psf}.fits; -dirty and -psf
optional) and every S23 source (#65's final-vs-Ows.json rows with used: true):
the annulus median (3-4 bmaj) of image, residual, dirty and restored model
(image - residual), and azimuthal-mean ring profiles (0.25 bmaj rings to 8
bmaj). One common geometry for every prefix: the beam of the first prefix's
image header. The PSF's ring profile about its peak and its sum within radii.
Pairwise medians over S23 of the differences are computed by `compare`.

    python diag.py compare PROFILES.json A B [A B ...]
    python diag.py annnull BLANKS.json SOURCES.json KIND PRE_A PRE_B

annnull: the null of the annulus-median difference A - B (KIND image,
residual or dirty): the same annulus (3-4 bmaj of A's image beam) at the
blank positions of a flux.py pair file (BLANKS.json, its "blanks" x, y),
10,000 bootstrap medians of 23 (seed 6566), against the S23 median.
"""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "flux-gap-65"))
from flux import _image, beam_pix, to_pix  # noqa: E402

KINDS = ("image", "residual", "dirty")
EDGES = np.arange(0, 8.0001, 0.25)


def ring_profile(d, x, y, bmaj):
    r0 = int(np.ceil(EDGES[-1] * bmaj)) + 2
    xi, yi = round(x), round(y)
    ny, nx = d.shape
    if not (r0 <= xi < nx - r0 and r0 <= yi < ny - r0):
        return None
    sub = d[yi - r0 : yi + r0 + 1, xi - r0 : xi + r0 + 1]
    yy, xx = np.mgrid[-r0 : r0 + 1, -r0 : r0 + 1]
    rr = np.hypot(xx + xi - x, yy + yi - y) / bmaj
    prof = []
    for lo, hi in zip(EDGES[:-1], EDGES[1:]):
        m = (rr >= lo) & (rr < hi)
        prof.append(float(sub[m].mean()) if m.any() else float("nan"))
    ann = (rr >= 3) & (rr <= 4)
    ap = rr <= 1.5
    return prof, float(np.median(sub[ann])), float(sub[ap].sum()), int(ap.sum())


def profiles(out, sources, *named):
    src = json.loads(Path(sources).read_text())
    s23 = [s for s in src["sources"] if s["used"]]
    first = named[0].split("=", 1)[1]
    _, hd0 = _image(f"{first}-MFS-image.fits")  # the first prefix must have an image
    bmaj, _, area = beam_pix(hd0)
    res = {"bmaj_pix": bmaj, "area_pix": area, "edges_bmaj": EDGES.tolist(), "arms": {}}
    for nm in named:
        name, pre = nm.split("=", 1)
        arm = {"prefix": pre, "sources": [], "psf": None}
        maps = {}
        for k in KINDS:
            p = Path(f"{pre}-MFS-{k}.fits")
            if p.exists():
                maps[k], hd = _image(p)
        if "image" in maps and "residual" in maps:
            maps["restored_model"] = maps["image"] - maps["residual"]
        img = "image" if Path(f"{pre}-MFS-image.fits").exists() else "dirty"
        _, hdi = _image(f"{pre}-MFS-{img}.fits")
        arm["beam_deg"] = [hdi["BMAJ"], hdi["BMIN"], hdi.get("BPA", 0.0)]
        for s in s23:
            x, y = to_pix(hdi, s["ra"], s["dec"])
            row = {"ra": s["ra"], "dec": s["dec"]}
            for k, d in maps.items():
                r = ring_profile(d, x, y, bmaj)
                row[k] = {"prof": r[0], "ann_median": r[1], "ap_sum": r[2], "ap_n": r[3]}
            arm["sources"].append(row)
        p = Path(f"{pre}-MFS-psf.fits")
        if p.exists():
            psf, hp = _image(p)
            cy, cx = np.unravel_index(np.argmax(psf), psf.shape)
            prof, ann, _, _ = ring_profile(psf, float(cx), float(cy), bmaj)
            yy, xx = np.mgrid[: psf.shape[0], : psf.shape[1]]
            rr = np.hypot(xx - cx, yy - cy) / bmaj
            arm["psf"] = {"peak": float(psf[cy, cx]), "prof": prof, "ann_median": ann,
                          "sum_r": {str(r): float(psf[rr <= r].sum() / area)
                                    for r in (1.5, 3, 4, 8, 16, 32)}}  # fmt: skip
        # whole-field medians (within 0.95 deg), for a global offset
        pix = abs(hdi["CDELT1"])
        shape = next(iter(maps.values())).shape
        yy, xx = np.mgrid[: shape[0], : shape[1]]
        inner = np.hypot(xx - hdi["CRPIX1"] + 1, yy - hdi["CRPIX2"] + 1) * pix <= 0.95
        arm["field_median"] = {k: float(np.median(d[inner])) for k, d in maps.items()}
        res["arms"][name] = arm
    Path(out).write_text(json.dumps(res, indent=1))


def compare(path, *pairs):
    p = json.loads(Path(path).read_text())
    area = p["area_pix"]
    n_ap = p["arms"][next(iter(p["arms"]))]["sources"][0]["image"]["ap_n"]
    out = {}
    for a, b in zip(pairs[::2], pairs[1::2]):
        A, B = p["arms"][a], p["arms"][b]
        row = {}
        for k in ("image", "residual", "dirty", "restored_model"):
            if k not in A["sources"][0] or k not in B["sources"][0]:
                continue
            dann = [sa[k]["ann_median"] - sb[k]["ann_median"]
                    for sa, sb in zip(A["sources"], B["sources"])]  # fmt: skip
            dprof = np.median([np.array(sa[k]["prof"]) - np.array(sb[k]["prof"])
                               for sa, sb in zip(A["sources"], B["sources"])], axis=0)  # fmt: skip
            row[k] = {"median_d_ann_ujy_beam": 1e6 * float(np.median(dann)),
                      "median_d_tB_ujy": -1e6 * float(np.median(dann)) * n_ap / area,
                      "median_d_prof_ujy_beam": [round(1e6 * v, 2) for v in dprof]}  # fmt: skip
        row["field_median_d_ujy_beam"] = {k: 1e6 * (A["field_median"][k] - B["field_median"][k])
                                          for k in A["field_median"] if k in B["field_median"]}  # fmt: skip
        if A["psf"] and B["psf"]:
            row["psf_d_prof"] = [round(x - y, 6) for x, y in zip(A["psf"]["prof"], B["psf"]["prof"])]
            row["psf_sum_r"] = {"A": A["psf"]["sum_r"], "B": B["psf"]["sum_r"]}
        out[f"{a}-{b}"] = row
    print(json.dumps(out, indent=1))


def annnull(blanks_json, sources, kind, pre_a, pre_b):
    bl = json.loads(Path(blanks_json).read_text())["blanks"]
    src = json.loads(Path(sources).read_text())
    s23 = [s for s in src["sources"] if s["used"]]
    img = "image" if Path(f"{pre_a}-MFS-image.fits").exists() else "dirty"
    _, hd = _image(f"{pre_a}-MFS-{img}.fits")
    bmaj = beam_pix(_image(f"{pre_a}-MFS-image.fits")[1] if img == "image" else hd)[0]
    a, _ = _image(f"{pre_a}-MFS-{kind}.fits")
    b, _ = _image(f"{pre_b}-MFS-{kind}.fits")

    def ann(d, x, y):
        return ring_profile(d, x, y, bmaj)[1]

    db = np.array([ann(a, p["x"], p["y"]) - ann(b, p["x"], p["y"]) for p in bl])
    ds = []
    for s in s23:
        x, y = to_pix(hd, s["ra"], s["dec"])
        ds.append(ann(a, x, y) - ann(b, x, y))
    rng = np.random.default_rng(6566)
    meds = np.median(db[rng.integers(0, db.size, (10000, len(ds)))], axis=1)
    lo, hi = np.percentile(meds, [2.5, 97.5])
    print(json.dumps({"kind": kind, "A": pre_a, "B": pre_b, "n_blank": int(db.size),
                      "S23_median_d_ann_ujy_beam": 1e6 * float(np.median(ds)),
                      "blank_median_d_ann_ujy_beam": 1e6 * float(np.median(db)),
                      "I_null_ujy_beam": [1e6 * float(lo), 1e6 * float(hi)]}))  # fmt: skip


if __name__ == "__main__":
    {"profiles": profiles, "compare": compare, "annnull": annnull}[sys.argv[1]](*sys.argv[2:])
