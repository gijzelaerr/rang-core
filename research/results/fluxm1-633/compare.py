# SPDX-License-Identifier: MIT
"""Read the saved R0s reports, two model pairs and gain stores. Pass the q/ extract."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import yaml
from astropy.io import fits
from astropy.wcs import WCS
from numcodecs import blosc


def read(path):
    return json.loads(path.read_bytes())


def fluxes(path):
    rows = read(path)["rows"]
    data = {(r["ra"], r["dec"]): (r["R"]["M1"], r["O"]["M1"]) for r in rows}
    assert len(data) == len(rows)
    return data


def apertures(path, coords):
    image, h = fits.getdata(path, header=True)
    image = image.squeeze()
    y, x = np.nonzero(image)
    flux = image[y, x].astype(float)
    radius = 1.5 * h["BMAJ"] / abs(h["CDELT1"])
    centres = WCS(h).celestial.all_world2pix(coords, 0)
    sums = [flux[np.hypot(x - i, y - j) <= radius].sum() for i, j in centres]
    return np.array(sums), set(zip(x, y)), flux.sum()


def chunk(path):
    meta = read(path / ".zarray")
    assert meta["shape"] == meta["chunks"] and meta["order"] == "C"
    raw = blosc.decompress((path / ".".join(["0"] * len(meta["shape"]))).read_bytes())
    return np.frombuffer(raw, dtype=meta["dtype"]).reshape(meta["shape"])


def gains(folder):
    store = folder / "gains.qc/Sd/Sd_0"
    g = chunk(store / "gains")[:, :, :, 0, ::3]
    ok = (chunk(store / "gain_flags")[..., 0] == 0) & np.isfinite(g).all(-1)
    with np.load(folder / "gains.qc.delays.npz") as z:
        return g, ok, z["delays_ns"][:, 0]


def compare_gains(r, f):
    a, va, da = gains(r)
    b, vb, db = gains(f)
    ok = va & vb
    phase = np.angle(b[ok] * a[ok].conj(), deg=True)
    delay = 1000 * (db - da)[ok.any(axis=1)]
    print("valid, changed flags", ok.sum(), (va != vb).sum())
    print("max amplitude error", max(abs(abs(g[ok]) - 1).max() for g in (a, b)))
    for label, v in (("degrees", phase), ("ps", delay)):
        print(label, "rms, abs p95", np.sqrt(np.mean(v**2)), np.percentile(abs(v), 95))


def compare_rounds(arms, final):
    rounds = []
    for stage in ("round-1", "round-2", "final"):
        folders = [arm / "selfcal/selfcal/ILTJ153010" / stage for arm in arms]
        models = []
        for arm, folder in zip(arms, folders):
            run = read(folder / "image-report.json")["run"]
            print(arm.name, stage, run["model_flux"], run["components"], run["stop"])
            for v in run["cycles"]:
                peak, target = v["peak_start"] * 1e6, v["threshold"] * 1e6
                print("peak, target (uJy)", peak, target, v["stop"], v["components"])
            if stage != "final":
                p = folder / "image-MFS-model.fits"
                hashes = read(arm / "result.json")["fits_sha256"]
                assert (
                    hashlib.sha256(p.read_bytes()).hexdigest()
                    == hashes[p.relative_to(arm / "selfcal").as_posix()]
                )
                m, support, total = apertures(p, list(final))
                assert abs(total - run["model_flux"]) < 1e-7
                models.append((m, support))
        if models:
            (a, sa), (b, sb) = models
            print("shared, R only, RF only", len(sa & sb), len(sa - sb), len(sb - sa))
            compare_gains(*folders)
            rounds.append((b, a))
    rounds.append(np.array(list(final.values())).T)
    common = np.all(np.array(rounds) > 0, axis=(0, 1))
    for b, a in rounds:
        both = (a > 0) & (b > 0)
        print("zeros R, RF", (a == 0).sum(), (b == 0).sum())
        for k in (both, common):
            ratio, delta = np.median(b[k] / a[k]), np.median(b[k] - a[k])
            print(k.sum(), "median RF/R, delta uJy", ratio, delta * 1e6)


def main(d):
    blosc.set_nthreads(1)
    arms = [d / name for name in ("rW-1", "rF-1")]
    r, f = [yaml.safe_load((arm / "selfcal.yaml").read_bytes()) for arm in arms]
    assert f["image"]["extra_args"][-1] == "-fast-subminor"
    f["image"]["extra_args"].pop()
    assert r == f
    pairs = d / "pairs"
    results = Path(__file__).resolve().parents[1]
    old = results / "caracal-compare-430/R0s/scatter/receipts/pairs"
    gate = read(d / "pairs.json")
    assert gate == read(results / "g7-nash/wsc38/receipts/pairs.json")
    final = fluxes(pairs / "flux-rF-1-R.json")
    compare_rounds(arms, final)
    rf, ref = np.array(list(final.values())).T
    quartiles = np.array_split(np.argsort(ref), 4)
    print(
        "RF/R by R flux quartile", [float(np.median(rf[k] / ref[k])) for k in quartiles]
    )
    control = fluxes(old / "flux-iC-r1.json")
    assert final.keys() == control.keys()
    ic, limited = np.array([control[k] for k in final]).T
    print(
        "RF/r1-Q, RF/iC, iC/r1-Q",
        np.median(rf / limited),
        np.median(rf / ic),
        np.median(ic / limited),
    )
    for key, scores in gate["pairs"].items():
        if key.startswith("rF-"):
            prefix, number, b = key.split("-", 2)
            a = f"{prefix}-{number}"
            x, y = np.array(list(fluxes(pairs / f"flux-{key}.json").values())).T
            q = [read(pairs / f"F-{arm}.json")["robust"] for arm in (a, b)]
            ratio, delta = np.median(x / y), np.median(x - y)
            assert ratio == scores["flux_m1"] and q[0] / q[1] == scores["q1_f"]
            print(key, len(x), (x < y).sum(), ratio, delta * 1e6, q[0] / q[1])


if __name__ == "__main__":
    main(Path(sys.argv[1]))
