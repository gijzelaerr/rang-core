"""Render a GeMClean image of ESO 137-006 as showcase PNGs: wide field, source, threads.

usage: python eso137_showcase_render.py IMAGE.fits RESIDUAL.fits OUTPREFIX "tool line"
       [--wide-deg 1.5] [--zoom-arcmin 22] [--threads-arcmin 9] [--floor-sigma 1]

Stretch: asinh on I / (k sigma), black below floor * sigma, white at a fraction of the
panel's peak; inferno colormap. sigma is the robust (1.4826 MAD) rms of the residual in an
off-source annulus 12'-25' from the phase centre; the plain standard deviation there (all
artefacts included) is reported too, and the dynamic range is quoted against it.
Apparent flux: no primary-beam correction. Writes OUTPREFIX_{wide,zoom,threads}.png and
OUTPREFIX_stats.json.
"""

import argparse
import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from astropy.io import fits
from astropy.wcs import WCS
from matplotlib.patches import Ellipse


def load(path):
    with fits.open(path) as h:
        hdr = h[0].header
        data = np.asarray(h[0].data, np.float64).squeeze()
    return data, hdr


def annulus(shape, hdr, r0_arcmin, r1_arcmin):
    ny, nx = shape
    y, x = np.ogrid[:ny, :nx]
    cy, cx = hdr["CRPIX2"] - 1, hdr["CRPIX1"] - 1
    r = np.hypot(x - cx, y - cy) * abs(hdr["CDELT2"]) * 60
    return (r >= r0_arcmin) & (r <= r1_arcmin)


def source_centre(img, hdr, sigma):
    """Flux-weighted centroid of pixels above 30 sigma within 8' of the phase centre."""
    m = annulus(img.shape, hdr, 0, 8) & (img > 30 * sigma)
    y, x = np.nonzero(m)
    w = img[y, x]
    px, py = (x * w).sum() / w.sum(), (y * w).sum() / w.sum()
    ra, dec = WCS(hdr).celestial.pixel_to_world_values(px, py)
    return float(ra), float(dec)


def stretch(img, sigma, k, floor, vmax):
    f = lambda x: np.arcsinh(x / (k * sigma))
    lo, hi = f(floor * sigma), f(vmax)
    return np.clip((f(img) - lo) / (hi - lo), 0, 1)


def panel(
    img,
    hdr,
    sigma,
    out,
    title,
    half_deg,
    center,
    k,
    floor,
    vmax_frac,
    bar_arcmin,
    caption,
    cmap,
):
    w = WCS(hdr).celestial
    ny, nx = img.shape
    cx, cy = w.world_to_pixel_values(*center)
    cdelt = abs(hdr["CDELT2"])
    hp = round(half_deg / cdelt)
    x0, x1 = max(0, int(cx) - hp), min(nx, int(cx) + hp)
    y0, y1 = max(0, int(cy) - hp), min(ny, int(cy) + hp)
    cut = img[y0:y1, x0:x1]
    vmax = vmax_frac * np.nanmax(cut)
    rgb = stretch(cut, sigma, k, floor, vmax)
    fig = plt.figure(figsize=(10, 10.9), dpi=160, facecolor="black")
    ax = fig.add_axes([0.0, 0.083, 1.0, 0.917], projection=w[y0:y1, x0:x1])
    ax.set_facecolor("black")
    ax.imshow(rgb, origin="lower", cmap=cmap, vmin=0, vmax=1, interpolation="lanczos")
    for c in ax.coords:
        c.set_ticklabel_visible(False)
        c.set_ticks_visible(False)
        c.set_axislabel("")
    ax.coords.frame.set_color("black")
    H, W = cut.shape
    bmaj, bmin, bpa = hdr["BMAJ"] / cdelt, hdr["BMIN"] / cdelt, hdr.get("BPA", 0.0)
    pad = max(1.5 * bmaj, 0.035 * W)
    # BPA is east of north; east is to the left, so the ellipse turns by +BPA from vertical
    ax.add_patch(
        Ellipse(
            (pad, pad),
            bmin,
            bmaj,
            angle=bpa,
            facecolor="none",
            edgecolor="white",
            lw=1.2,
        )
    )
    blen = bar_arcmin * 60.0 / (cdelt * 3600.0)
    xb, yb = W - 0.04 * W - blen, 0.035 * H
    ax.plot([xb, xb + blen], [yb, yb], color="white", lw=2)
    lab = f"{bar_arcmin:g}′" if bar_arcmin >= 1 else f"{bar_arcmin * 60:g}″"
    ax.text(
        xb + blen / 2,
        yb + 0.012 * H,
        lab,
        color="white",
        ha="center",
        va="bottom",
        fontsize=12,
    )
    ax.text(
        0.025 * W,
        0.975 * H,
        title,
        color="white",
        fontsize=15,
        va="top",
        ha="left",
        weight="bold",
    )
    ax.text(
        0.975 * W,
        0.975 * H,
        "N ↑  E ←",
        color="#bbbbbb",
        fontsize=10,
        va="top",
        ha="right",
    )
    ax.set_xlim(-0.5, W - 0.5)
    ax.set_ylim(-0.5, H - 0.5)
    fig.text(
        0.02,
        0.042,
        caption + f"\nasinh stretch, black at {floor:g}σ, white at "
        f"{vmax * 1e3:.1f} mJy/beam; apparent flux (no primary-beam correction)",
        color="#dddddd",
        fontsize=8.6,
        va="center",
        ha="left",
        family="monospace",
    )
    fig.savefig(out, facecolor="black", dpi=160)
    plt.close(fig)
    return {
        "vmax_jy": float(vmax),
        "half_deg": half_deg,
        "center": list(center),
        "cut_px": [int(x0), int(x1), int(y0), int(y1)],
        "k": k,
        "floor_sigma": floor,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("residual")
    ap.add_argument("prefix")
    ap.add_argument("tool")
    ap.add_argument("--wide-deg", type=float, default=1.5)
    ap.add_argument("--zoom-arcmin", type=float, default=22.0)
    ap.add_argument("--threads-arcmin", type=float, default=9.0)
    ap.add_argument("--k", type=float, default=4.0)
    ap.add_argument("--k-wide", type=float, default=None)
    ap.add_argument("--floor-sigma", type=float, default=1.0)
    ap.add_argument("--vmax-wide", type=float, default=0.15)
    ap.add_argument("--vmax-zoom", type=float, default=0.5)
    ap.add_argument("--vmax-threads", type=float, default=0.12)
    ap.add_argument("--cmap", default="inferno")
    a = ap.parse_args()
    img, hdr = load(a.image)
    res, _ = load(a.residual)
    ring = annulus(res.shape, hdr, 12, 25)
    r = res[ring]
    sigma = 1.4826 * np.median(np.abs(r - np.median(r)))
    std = float(np.std(r))
    peak = float(np.nanmax(img))
    nu = hdr.get("CRVAL3", np.nan) / 1e6
    bmaj, bmin = hdr["BMAJ"] * 3600, hdr["BMIN"] * 3600
    centre = source_centre(img, hdr, sigma)
    stats = {
        "image": a.image,
        "residual": a.residual,
        "freq_mhz": nu,
        "bmaj_arcsec": bmaj,
        "bmin_arcsec": bmin,
        "bpa_deg": hdr.get("BPA"),
        "pixel_arcsec": abs(hdr["CDELT2"]) * 3600,
        "size": list(img.shape),
        "peak_jy_beam": peak,
        "rms_mad_jy_beam": float(sigma),
        "rms_std_jy_beam": std,
        "rms_region": "residual, annulus 12'-25' from the phase centre",
        "dynamic_range_std": peak / std,
        "dynamic_range_mad": peak / sigma,
        "min_jy_beam": float(np.nanmin(img)),
        "source_centre_deg": centre,
    }
    cap = (
        f"ESO 137-006 | MeerKAT L band, {nu:.0f} MHz | beam {bmaj:.1f}″×{bmin:.1f}″ | "
        f"rms {std * 1e6:.0f} µJy/beam (MAD {sigma * 1e6:.0f}) | peak/rms {peak / std:,.0f}\n"
        f"{a.tool}"
    )
    stats["wide"] = panel(
        img,
        hdr,
        sigma,
        a.prefix + "_wide.png",
        "ESO 137-006 field",
        a.wide_deg / 2,
        (hdr["CRVAL1"], hdr["CRVAL2"]),
        a.k if a.k_wide is None else a.k_wide,
        a.floor_sigma,
        a.vmax_wide,
        10,
        cap,
        a.cmap,
    )
    stats["zoom"] = panel(
        img,
        hdr,
        sigma,
        a.prefix + "_zoom.png",
        "ESO 137-006",
        a.zoom_arcmin / 120,
        centre,
        a.k,
        a.floor_sigma,
        a.vmax_zoom,
        2,
        cap,
        a.cmap,
    )
    stats["threads"] = panel(
        img,
        hdr,
        sigma,
        a.prefix + "_threads.png",
        "ESO 137-006: the threads between the lobes",
        a.threads_arcmin / 120,
        centre,
        a.k,
        a.floor_sigma,
        a.vmax_threads,
        1,
        cap,
        a.cmap,
    )
    with open(a.prefix + "_stats.json", "w") as f:
        json.dump(stats, f, indent=1)
    print(
        json.dumps(
            {k: v for k, v in stats.items() if not isinstance(v, dict)}, indent=1
        )
    )


if __name__ == "__main__":
    main()
