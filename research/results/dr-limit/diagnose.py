# SPDX-License-Identifier: MIT
"""diagnose.py IMAGE_PREFIX [CHANNELS]: where a restored image's negatives sit.

For research/dr-limit.md. IMAGE_PREFIX is a gemclean -name prefix whose
-MFS-{image,residual,model,psf}.fits and per-channel residuals exist. Prints

1. whether the channel residuals average to the MFS residual (least-squares
   weights), so that a channel table says nothing the MFS image does not;
2. the negative model (total, minimum, pixels) and the deepest restored
   negatives split into residual and restored model, with the model there;
3. for the brightest isolated compact sources: off-axis radius, peak, the
   deepest restored negative within 6 beams over the peak, the direction of
   that negative against the radial direction, the residual's even and odd
   parts between 1 and 6 beams, and its correlation with the PSF;
4. the peak loss expected from bandwidth and time smearing at those radii.
"""

import json
import sys

import numpy as np
from astropy.io import fits
from scipy import ndimage

CHAN_HZ, MID_HZ, STEP_S = 1671875.0, 1283.8955e6, 7.997  # the averaged MS


def load(path):
    return np.asarray(fits.getdata(path), np.float64).squeeze()


def main(prefix, channels=6):
    img, res = load(f"{prefix}-MFS-image.fits"), load(f"{prefix}-MFS-residual.fits")
    mod, psf = load(f"{prefix}-MFS-model.fits"), load(f"{prefix}-MFS-psf.fits")
    head = fits.getheader(f"{prefix}-MFS-image.fits")
    cell = abs(head["CDELT2"]) * 3600
    beam = np.sqrt(head["BMAJ"] * head["BMIN"]) * 3600
    n = img.shape[0]
    y, x = np.indices(img.shape)
    rr = np.hypot(x - n / 2, y - n / 2) * cell / 60
    ring = res[(rr >= 12) & (rr <= 25)]
    sigma = 1.4826 * np.median(abs(ring - np.median(ring)))
    out = {"cell_arcsec": cell, "beam_arcsec": beam, "sigma_ujy": sigma * 1e6}
    print(
        f"cell {cell:.2f} arcsec, beam {beam:.2f} arcsec, sigma {sigma * 1e6:.2f} uJy"
    )

    # 1. channel residuals against the MFS residual
    inner = (slice(n // 2 - 400, n // 2 + 400),) * 2
    chans = [load(f"{prefix}-{c:04d}-residual.fits")[inner] for c in range(channels)]
    a = np.stack([c.ravel() for c in chans], 1)
    w, *_ = np.linalg.lstsq(a, res[inner].ravel(), rcond=None)
    left = res[inner].ravel() - a @ w
    out["channel_weights"] = w.tolist()
    out["mfs_minus_weighted_channels_rms_ujy"] = left.std() * 1e6
    print(
        "MFS residual = sum w_c channel residual: w =",
        np.round(w, 4),
        f"sum {w.sum():.4f}; what is left has rms {left.std() * 1e6:.3f} uJy "
        f"of {res[inner].std() * 1e6:.2f}",
    )

    # 2. the negative model
    neg = mod < 0
    out["model_jy"] = mod.sum()
    out["negative_model_jy"] = mod[neg].sum()
    out["model_min_mjy"] = mod.min() * 1e3
    big = abs(mod) > 1e-7
    print(
        f"model {mod.sum():.3f} Jy, negative part {mod[neg].sum():.3f} Jy; pixels above "
        f"0.1 uJy in size: {big.sum()}, of which negative {(big & neg).sum()} "
        f"holding {mod[big & neg].sum():.3f} Jy; minimum {mod.min() * 1e3:.3f} mJy per pixel"
    )
    print()
    print(
        "deepest restored negatives: r('), value (sigma), residual there, restored model"
    )
    print(
        "there, model within 3 beams (positive, negative mJy), brightest within 80 arcsec"
    )
    work, deep = img.copy(), []
    b3 = round(3 * beam / cell)
    for _ in range(10):
        my, mx = np.unravel_index(work.argmin(), work.shape)
        box = mod[my - b3 : my + b3 + 1, mx - b3 : mx + b3 + 1]
        wide = img[max(my - 53, 0) : my + 54, max(mx - 53, 0) : mx + 54]
        row = {
            "r_arcmin": rr[my, mx],
            "value_ujy": img[my, mx] * 1e6,
            "value_sigma": img[my, mx] / sigma,
            "residual_ujy": res[my, mx] * 1e6,
            "restored_model_ujy": (img[my, mx] - res[my, mx]) * 1e6,
            "model_pos_mjy": box[box > 0].sum() * 1e3,
            "model_neg_mjy": box[box < 0].sum() * 1e3,
            "brightest_near_mjy": wide.max() * 1e3,
            "x": int(mx),
            "y": int(my),
        }
        deep.append(row)
        print(
            "  {:5.1f} {:6.0f} uJy ({:6.1f}) {:7.0f} {:7.0f}   {:9.2f} {:9.2f}   {:8.2f}".format(
                *tuple(list(row.values())[:8])
            )
        )
        work[max(my - 40, 0) : my + 41, max(mx - 40, 0) : mx + 41] = 0
    out["deepest_negatives"] = deep

    # 3. isolated compact sources
    peaks = (img == ndimage.maximum_filter(img, 81)) & (img > 3e-3) & (rr < 55)
    small = ndimage.uniform_filter(img, 5) * 25
    wide = ndimage.uniform_filter(img, 41) * 41**2
    r6 = round(6 * beam / cell)
    yy, xx = np.indices((2 * r6 + 1,) * 2)
    rad = np.hypot(xx - r6, yy - r6) * cell / beam
    annulus = (rad >= 1.0) & (rad <= 6.0)
    c = psf.shape[0] // 2
    pcut = psf[c - r6 : c + r6 + 1, c - r6 : c + r6 + 1]
    rows = []
    print(
        "\n r(')  peak(mJy) compact  neg/peak   neg(uJy) dist(beam) angle(deg)"
        "  res rms/sig  even   odd   corr(psf)"
    )
    for py, px in sorted(zip(*np.nonzero(peaks)), key=lambda p: -img[p]):
        if min(py, px) < r6 + 1 or max(py, px) > n - r6 - 2:
            continue
        compact = small[py, px] / wide[py, px]
        if compact < 0.6:
            continue
        s = (slice(py - r6, py + r6 + 1), slice(px - r6, px + r6 + 1))
        icut, rcut = img[s], res[s]
        where = np.where(annulus, icut, np.inf).argmin()
        ny, nx = np.unravel_index(where, icut.shape)
        to_neg = np.array([nx - r6, ny - r6], float)
        radial = np.array([px - n / 2, py - n / 2], float)
        cosang = abs(to_neg @ radial) / (
            np.linalg.norm(to_neg) * np.linalg.norm(radial)
        )
        angle = np.degrees(np.arccos(min(cosang, 1.0)))  # 0 radial, 90 tangential
        flip = rcut[::-1, ::-1]
        even, odd = (rcut + flip)[annulus] / 2, (rcut - flip)[annulus] / 2
        near = rad <= 6
        corr = np.corrcoef(rcut[near], pcut[near])[0, 1]
        row = {
            "r_arcmin": rr[py, px],
            "peak_mjy": img[py, px] * 1e3,
            "compact": compact,
            "neg_over_peak": -icut[ny, nx] / img[py, px],
            "neg_ujy": icut[ny, nx] * 1e6,
            "neg_dist_beam": rad[ny, nx],
            "neg_angle_deg": angle,
            "res_rms_sigma": rcut[annulus].std() / sigma,
            "even_sigma": even.std() / sigma,
            "odd_sigma": odd.std() / sigma,
            "corr_psf": corr,
            "x": int(px),
            "y": int(py),
        }
        rows.append(row)
        print(
            "{:5.1f} {:9.2f} {:7.2f} {:9.5f} {:9.0f} {:8.1f} {:9.0f} {:11.2f} {:6.2f} {:6.2f} {:8.2f}".format(
                *tuple(row[k] for k in list(row)[:11])
            )
        )
        if len(rows) == 20:
            break
    out["sources"] = rows
    r = np.array([q["r_arcmin"] for q in rows])
    f = np.array([q["neg_over_peak"] for q in rows])
    floor = np.array([3 * sigma / (q["peak_mjy"] * 1e-3) for q in rows])
    print(
        f"neg/peak against radius: Spearman {np.corrcoef(np.argsort(np.argsort(r)), np.argsort(np.argsort(f)))[0, 1]:.2f}; median inside 10' {np.median(f[r < 10]):.5f}, outside {np.median(f[r >= 10]):.5f}; "
        f"a 3 sigma noise minimum alone gives a median of {np.median(floor):.5f}"
    )

    # 4. smearing (Bridle & Schwab 1999, square band and Gaussian taper; time at the pole limit)
    print(
        f"\nexpected peak loss from averaging (band {CHAN_HZ / 1e6:.3f} MHz, {STEP_S:.1f} s):"
    )
    for q in (5.0, 10.0, 15.0, 25.0, 40.0):
        beta = CHAN_HZ / MID_HZ * q * 60 / beam
        band = 1 - 1 / np.sqrt(1 + 0.939 * beta**2)
        time = 1.22e-9 * (q * 60 / beam) ** 2 * STEP_S**2
        print(f"  {q:4.0f}': bandwidth {band * 100:.3f} %, time {time * 100:.3f} %")
    return out


if __name__ == "__main__":
    result = main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 6)
    if len(sys.argv) > 3:
        with open(sys.argv[3], "w") as handle:
            json.dump(result, handle, indent=1)
