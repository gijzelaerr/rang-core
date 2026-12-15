# SPDX-License-Identifier: MIT
"""Per-round self-calibration quality (issue #120, part 1): numbers read from
a round's images and its solution, written to the selfcal stage summary.
Report only: nothing here changes an image, a solution or a column.

Image numbers (`image_quality`), from the MFS images when there are several
output channels: the residual's robust rms (1.4826 × MAD about the median)
over the whole image, inside a radius of a quarter of the smaller side
(inner) and outside 0.4 of it (outer); the restored image's peak and peak
over the whole residual rms; the model's total and negative flux.

Gain numbers (`gain_quality`), on the unflagged solutions: per antenna and
hand, the standard deviation of the gain phase about its circular mean
(degrees) and of the amplitude over the time and frequency bins; reported
as the median and maximum over antennas, with the worst antenna, plus the
flagged fraction and the clipped count of the solve.
"""

from pathlib import Path

import numpy as np

INNER, OUTER = 0.25, 0.4
MAD_NORMAL = 1.4826


def _fits(path):
    """The pixels of `path`, or None when it is missing or not a FITS image
    (a report never fails the stage)."""
    from astropy.io import fits

    if not Path(path).is_file():
        return None
    try:
        with fits.open(str(path), memmap=False) as hdus:
            data = hdus[0].data
            return None if data is None else np.asarray(data, np.float64).squeeze()
    except (OSError, ValueError, TypeError):
        return None


def image_paths(prefix, channels_out=1):
    """The image, residual and model FITS of a gemclean `prefix`: the MFS
    ones with several output channels, else the plain ones."""
    tag = "-MFS" if int(channels_out) > 1 else ""
    return {k: Path(f"{prefix}{tag}-{k}.fits") for k in ("image", "residual", "model")}


def _robust_rms(x):
    x = x[np.isfinite(x)]
    if not x.size:
        return None
    return float(MAD_NORMAL * np.median(np.abs(x - np.median(x))))


def image_quality(prefix, channels_out=1):
    """The image numbers of a round (module docstring); a missing or
    unreadable file leaves its numbers out."""
    paths = image_paths(prefix, channels_out)
    out = {}
    r = _fits(paths["residual"])
    if r is not None and r.ndim >= 2:
        if r.ndim > 2:
            r = r.reshape(-1, *r.shape[-2:])[0]
        ny, nx = r.shape
        y, x = np.ogrid[:ny, :nx]
        rad = np.hypot(y - (ny - 1) / 2, x - (nx - 1) / 2) / min(nx, ny)
        out["residual_rms"] = _robust_rms(r)
        out["residual_rms_inner"] = _robust_rms(r[rad < INNER])
        out["residual_rms_outer"] = _robust_rms(r[rad > OUTER])
    img = _fits(paths["image"])
    if img is not None:
        peak = float(np.nanmax(img)) if np.isfinite(img).any() else None
        out["peak"] = peak
        rms = out.get("residual_rms")
        out["peak_over_rms"] = peak / rms if peak is not None and rms else None
    m = _fits(paths["model"])
    if m is not None:
        m = m[np.isfinite(m)]
        out["model_flux"] = float(m.sum())
        out["model_negative_flux"] = float(m[m < 0].sum())
    return out


def gain_quality(sol):
    """The gain numbers of a `cal_selfcal.SelfcalSolution` (module docstring)."""
    g = np.asarray(sol.gains)  # (time bin, freq bin, antenna, hand)
    f = np.asarray(sol.flags, bool)  # the same shape
    nant = g.shape[2]
    phase = np.full((nant, g.shape[3]), np.nan)
    amp = np.full_like(phase, np.nan)
    for a in range(nant):
        for h in range(g.shape[3]):
            v = g[:, :, a, h][~f[:, :, a, h]]
            v = v[np.isfinite(v)]
            if v.size < 2:
                continue
            mean = np.angle(v.mean())
            phase[a, h] = float(np.degrees(np.angle(v * np.exp(-1j * mean)).std()))
            amp[a, h] = float(np.abs(v).std())
    per_ant = np.nanmax(phase, axis=1) if np.isfinite(phase).any() else phase[:, 0]
    out = {
        "flagged_fraction": float(f.any(-1).mean()),  # as the solve summary
        "clipped": int(getattr(sol, "clipped", 0)),
    }
    if np.isfinite(per_ant).any():
        worst = int(np.nanargmax(per_ant))
        out.update(
            phase_rms_deg_median=float(np.nanmedian(per_ant)),
            phase_rms_deg_max=float(per_ant[worst]),
            phase_rms_worst_antenna=worst,
            amplitude_rms_median=float(np.nanmedian(np.nanmax(amp, axis=1))),
        )
    return out
