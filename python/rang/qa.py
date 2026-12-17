# SPDX-License-Identifier: MIT
"""`rang-core qa IMAGE`: an image's astrometry and flux scale against the
RACS, NVSS and SUMSS surveys (issue #394), clean-room (aimfast is GPL-3.0
and is the oracle, not a source).

- Sources: rang's own island finder (`find_sources`, PyBDSF's default
  thresholds: islands above 3 sigma that peak above 5 sigma; position the
  island's flux-weighted centroid, flux the island's sum over the beam
  area), or a PyBDSF source list (`read_pybdsf`).
- Catalogues: `read_catalogue(path, survey)` reads a VizieR export (TSV as
  `asu-tsv` writes it, CSV, FITS or VOTable) or a CASDA one, by the
  survey's column names (`SURVEYS`); positions in degrees or sexagesimal,
  fluxes in mJy unless the table carries a unit.
- Cross-match (`crossmatch`): each catalogue source inside the image to its
  nearest image source within `radius_arcsec`, one to one (the closest pair
  first). Offsets are image minus catalogue (RA times cos Dec), flux ratios
  image over catalogue scaled to the image frequency with a spectral index.
- `qa(...)`: the rms (1.4826 MAD of the residual, else of the image), the
  peak and dynamic range, the sources, and one record per catalogue, as
  JSON.

The PyBDSF + aimfast comparison on ESO 137-006 and E2-N (the issue's
validation) needs those tools on a host; it is not a unit test.
"""

import argparse
import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

MAD_TO_SIGMA = 1.4826
FWHM_AREA = math.pi / (4.0 * math.log(2.0))  # Gaussian beam area / (BMAJ BMIN)


@dataclass(frozen=True)
class Survey:
    """A survey's frequency and the column names its exports use."""

    name: str
    freq_hz: float
    ra: tuple
    dec: tuple
    flux: tuple
    flux_err: tuple


# Column names as VizieR (NVSS VIII/65, SUMSS VIII/81B, RACS-low DR1) and
# CASDA (RACS) write them; the first one present is used.
_RA = ("RAJ2000", "_RAJ2000", "RA", "ra", "RA_deg", "ra_deg_cont", "RAdeg")
_DEC = ("DEJ2000", "_DEJ2000", "DEC", "Dec", "dec", "Dec_deg", "dec_deg_cont", "DEdeg")
SURVEYS = {
    "nvss": Survey(
        "NVSS",
        1.4e9,
        _RA,
        _DEC,
        ("S1.4", "S1_4", "S_1.4", "Flux"),
        ("e_S1.4", "e_S1_4"),
    ),
    "sumss": Survey(
        "SUMSS", 843e6, _RA, _DEC, ("St", "Sint", "S843"), ("e_St", "e_Sint")
    ),
    "racs": Survey(
        "RACS-low",
        887.5e6,
        _RA,
        _DEC,
        ("Total_flux", "Ftot", "Fint", "Total_flux_Source", "flux_int", "Stot"),
        ("E_Total_flux", "e_Ftot", "e_Fint", "E_Total_flux_Source", "flux_int_err"),
    ),
}


@dataclass
class Catalogue:
    """Sources: positions (deg), fluxes (Jy), flux errors (Jy, NaN when
    absent) at `freq_hz`."""

    name: str
    freq_hz: float
    ra: np.ndarray
    dec: np.ndarray
    flux: np.ndarray
    flux_err: np.ndarray
    path: str = ""

    def __len__(self):
        return len(self.ra)


# -- reading ------------------------------------------------------------------


def _vizier_tsv(path):
    """A VizieR `asu-tsv` file: `#` comments, the column names, a units
    line, a dashes line, then rows; returns (names, units, rows)."""
    lines = [
        ln.rstrip("\r\n")
        for ln in Path(path).read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.startswith("#")
    ]
    names = [c.strip() for c in lines[0].split("\t")]
    rest = lines[1:]
    units = [""] * len(names)

    def dashes(line):
        return set(line.replace("\t", "").strip()) <= set("-")

    if len(rest) > 1 and not dashes(rest[0]) and dashes(rest[1]):
        units = [c.strip() for c in rest[0].split("\t")]
        rest = rest[1:]
    if rest and dashes(rest[0]):
        rest = rest[1:]
    rows = [[c.strip() for c in ln.split("\t")] for ln in rest]
    return names, units, rows


def _srl(path):
    """PyBDSF's ASCII source list: `#` lines, the last of which names the
    columns, then whitespace-separated rows."""
    names, rows = None, []
    for ln in Path(path).read_text(encoding="utf-8").splitlines():
        if ln.startswith("#"):
            if ln[1:].split():
                names = ln[1:].split()
        elif ln.strip():
            rows.append(ln.split())
    if names is None:
        raise ValueError(f"{path}: no column names")
    return {n: ([r[i] for r in rows], "") for i, n in enumerate(names)}


def _table(path):
    """Columns of a catalogue file as {name: (values, unit)}."""
    path = Path(path)
    if path.suffix.lower() == ".srl":
        return _srl(path)
    text_like = path.suffix.lower() in (".tsv", ".txt", ".tab", "")
    if text_like and path.suffix.lower() != ".csv":
        head = path.read_text(encoding="utf-8", errors="replace")[:4096]
        if "\t" in head:
            names, units, rows = _vizier_tsv(path)
            cols = {}
            for i, n in enumerate(names):
                cols[n] = ([r[i] if i < len(r) else "" for r in rows], units[i])
            return cols
    from astropy.table import Table

    fmt = {".csv": "ascii.csv"}.get(path.suffix.lower())
    t = Table.read(path, format=fmt) if fmt else Table.read(path)
    return {
        n: (list(t[n]), "" if t[n].unit is None else str(t[n].unit)) for n in t.colnames
    }


def _pick(cols, names, what, path):
    for n in names:
        if n in cols:
            return n
    lower = {c.lower(): c for c in cols}
    for n in names:
        if n.lower() in lower:
            return lower[n.lower()]
    if what is None:
        return None
    raise ValueError(f"{path}: no {what} column (looked for {', '.join(names)})")


def _angles(values, unit, hours):
    """Degrees from numbers (deg, or rad by unit) or sexagesimal strings."""
    try:
        out = np.array([float(v) for v in values], float)
    except (TypeError, ValueError):
        from astropy.coordinates import Angle

        out = np.array(
            [
                Angle(
                    str(v).strip().replace(" ", ":"), "hourangle" if hours else "deg"
                ).deg
                for v in values
            ]
        )
        return out
    if unit.strip().lower() in ("rad", "radian", "radians"):
        out = np.degrees(out)
    return out


def _fluxes(values, unit, default="mJy"):
    """Jy from numbers in `unit` (mJy when the table says nothing)."""
    out = np.array(
        [
            float(v) if str(v).strip() not in ("", "--", "nan") else np.nan
            for v in values
        ],
        float,
    )
    unit = (unit or default).strip().replace("/beam", "").replace(".beam-1", "")
    scale = {"jy": 1.0, "mjy": 1e-3, "ujy": 1e-6, "µjy": 1e-6, "uJy": 1e-6}
    if unit.lower() not in scale:
        raise ValueError(f"flux unit {unit!r}: Jy, mJy or uJy")
    return out * scale[unit.lower()]


def read_catalogue(path, survey, freq_hz=None, flux_unit="mJy"):
    """A survey catalogue file (`survey`: racs, nvss or sumss)."""
    key = str(survey).lower()
    if key not in SURVEYS:
        raise ValueError(f"survey {survey!r}: one of {', '.join(SURVEYS)}")
    s = SURVEYS[key]
    cols = _table(path)
    ra_n = _pick(cols, s.ra, "RA", path)
    dec_n = _pick(cols, s.dec, "Dec", path)
    f_n = _pick(cols, s.flux, "flux", path)
    e_n = _pick(cols, s.flux_err, None, path)
    ra_v, ra_u = cols[ra_n]
    sexagesimal = any(":" in str(v) or " " in str(v).strip() for v in ra_v[:5])
    ra_u_low = str(ra_u or "").strip().lower()
    ra_in_hours = sexagesimal and not ("deg" in ra_u_low and "h" not in ra_u_low)
    ra = _angles(ra_v, ra_u, hours=ra_in_hours)
    dec = _angles(*cols[dec_n], hours=False)
    flux = _fluxes(cols[f_n][0], cols[f_n][1], flux_unit)
    err = (
        _fluxes(cols[e_n][0], cols[e_n][1] or cols[f_n][1], flux_unit)
        if e_n
        else np.full(len(flux), np.nan)
    )
    keep = np.isfinite(ra) & np.isfinite(dec) & np.isfinite(flux)
    return Catalogue(
        s.name, float(freq_hz or s.freq_hz), ra[keep], dec[keep], flux[keep],
        err[keep], str(path),
    )  # fmt: skip


PYBDSF = Survey(
    "PyBDSF",
    0.0,
    ("RA",),
    ("DEC", "Dec"),
    ("Total_flux",),
    ("E_Total_flux",),
)


def read_pybdsf(path, freq_hz):
    """A PyBDSF source list (FITS, CSV or its ASCII `.srl`), fluxes in Jy."""
    cols = _table(path)
    ra = _angles(*cols[_pick(cols, PYBDSF.ra, "RA", path)], hours=False)
    dec = _angles(*cols[_pick(cols, PYBDSF.dec, "DEC", path)], hours=False)
    f_n = _pick(cols, PYBDSF.flux, "Total_flux", path)
    e_n = _pick(cols, PYBDSF.flux_err, None, path)
    flux = _fluxes(cols[f_n][0], cols[f_n][1], "Jy")
    err = (
        _fluxes(cols[e_n][0], cols[e_n][1], "Jy") if e_n else np.full(len(flux), np.nan)
    )
    return Catalogue("PyBDSF", float(freq_hz or 0.0), ra, dec, flux, err, str(path))


# -- the image ----------------------------------------------------------------


@dataclass
class Image:
    data: np.ndarray
    wcs: object
    header: object
    freq_hz: float | None
    path: str

    @property
    def beam_deg(self):
        h = self.header
        if "BMAJ" not in h or "BMIN" not in h:
            return None
        return float(h["BMAJ"]), float(h["BMIN"]), float(h.get("BPA", 0.0))

    @property
    def pixel_area_deg2(self):
        from astropy.wcs.utils import proj_plane_pixel_area

        return float(proj_plane_pixel_area(self.wcs))


def _axis_hz(header, axis, path):
    """Frequency in Hz of pixel 1 on `FREQ` axis `axis` (`CRVAL`, `CRPIX`,
    `CDELT` in `CUNIT`, defaulting to Hz per the FITS standard; issue #559)."""
    from astropy import units as u

    unit = str(header.get(f"CUNIT{axis}", "") or "").strip() or "Hz"
    try:
        scale = u.Unit(unit).to(u.Hz)
    except (ValueError, u.UnitConversionError) as err:
        raise ValueError(
            f"{path}: CUNIT{axis} = {unit!r} is not a frequency unit"
        ) from err
    offset = (1.0 - float(header.get(f"CRPIX{axis}", 1.0))) * float(
        header.get(f"CDELT{axis}", 0.0)
    )
    value = float(header[f"CRVAL{axis}"]) + offset
    return value if unit == "Hz" else value * scale


def read_image(path):
    """The first plane of a FITS image, its celestial WCS and frequency."""
    from astropy.io import fits
    from astropy.wcs import WCS

    with fits.open(path, memmap=False) as hdus:
        header = hdus[0].header.copy()
        raw = hdus[0].data
        if raw is not None and getattr(raw, "ndim", 0) > 2:
            raw = raw[(0,) * (raw.ndim - 2)]
        data = np.asarray(raw, np.float64)
    if data.ndim < 2:
        raise ValueError(f"{path}: no image in the primary HDU")
    while data.ndim > 2:
        data = data[0]
    freq = None
    for axis in range(1, header.get("NAXIS", 0) + 1):
        if str(header.get(f"CTYPE{axis}", "")).upper().startswith("FREQ"):
            freq = _axis_hz(header, axis, path)
    if freq is None and "RESTFRQ" in header:
        freq = float(header["RESTFRQ"])
    return Image(data, WCS(header).celestial, header, freq, str(path))


def robust_rms(values):
    flat = np.asarray(values, np.float64).ravel()
    if not flat.size:
        return None
    with np.errstate(over="ignore", invalid="ignore"):
        all_finite = math.isfinite(float(np.sum(flat)))
    buf = flat.copy() if all_finite else flat[np.isfinite(flat)]
    n = buf.size
    if not n:
        return None
    k = n // 2
    buf.partition(k)
    hi = float(buf[k])
    if n & 1:
        med = hi
    else:
        lo = float(buf[:k].max())
        s = lo + hi
        med = 0.5 * s if math.isfinite(s) else (0.5 * lo + 0.5 * hi)
    np.subtract(buf, med, out=buf)
    np.abs(buf, out=buf)
    buf.partition(k)
    hi2 = float(buf[k])
    if n & 1:
        mad = hi2
    else:
        lo2 = float(buf[:k].max())
        s2 = lo2 + hi2
        mad = 0.5 * s2 if math.isfinite(s2) else (0.5 * lo2 + 0.5 * hi2)
    return float(MAD_TO_SIGMA * mad)


def find_sources(image, rms, thresh_isl=3.0, thresh_pix=5.0):
    """Islands of pixels above `thresh_isl` rms whose peak is above
    `thresh_pix` rms (edge-connected, `rang.mask.label`). Per island: the
    flux-weighted centroid (deg), the peak (Jy/beam), the sum over the beam
    area (Jy; the image is in Jy/beam), the pixel count."""
    from . import mask

    beam = image.beam_deg
    if beam is None:
        raise ValueError(f"{image.path}: no BMAJ/BMIN in the header (the beam)")
    if (
        not math.isfinite(beam[0])
        or not math.isfinite(beam[1])
        or beam[0] <= 0
        or beam[1] <= 0
    ):
        raise ValueError(
            f"{image.path}: BMAJ/BMIN ({beam[0]}, {beam[1]}) must be positive finite"
        )
    if not rms or rms <= 0:
        raise ValueError("the image rms is zero: nothing to threshold against")
    data = np.where(np.isfinite(image.data), image.data, 0.0)
    labels, count = mask.label(data > thresh_isl * rms)
    beam_pix = FWHM_AREA * beam[0] * beam[1] / image.pixel_area_deg2
    if not count:
        return Catalogue("rang", image.freq_hz or 0.0, *(np.zeros(0),) * 4, image.path)
    idx = labels.ravel()
    flat = data.ravel()
    rows, cols = np.indices(data.shape)
    n = count + 1
    total = np.bincount(idx, weights=flat, minlength=n)
    wr = np.bincount(idx, weights=flat * rows.ravel(), minlength=n)
    wc = np.bincount(idx, weights=flat * cols.ravel(), minlength=n)
    peak = np.full(n, -np.inf)
    np.maximum.at(peak, idx, flat)
    npix = np.bincount(idx, minlength=n)
    keep = np.arange(n)[1:][peak[1:] > thresh_pix * rms]
    y = wr[keep] / total[keep]
    x = wc[keep] / total[keep]
    world = image.wcs.pixel_to_world(x, y)
    icrs = world.icrs
    cat = Catalogue(
        "rang", float(image.freq_hz or 0.0), np.asarray(icrs.ra.deg, float),
        np.asarray(icrs.dec.deg, float), total[keep] / beam_pix,
        np.full(len(keep), np.nan), image.path,
    )  # fmt: skip
    cat.peak = peak[keep]
    cat.npix = npix[keep]
    return cat


def in_image(image, ra, dec, margin_pix=0):
    """Whether each position falls inside the image's finite pixels."""
    from astropy import units as u
    from astropy.coordinates import SkyCoord

    if not len(ra):
        return np.zeros(0, bool)
    x, y = image.wcs.world_to_pixel(SkyCoord(ra * u.deg, dec * u.deg))
    x, y = np.asarray(x), np.asarray(y)
    ny, nx = image.data.shape
    ok = np.isfinite(x) & np.isfinite(y)
    ok &= (x >= margin_pix - 0.5) & (x <= nx - 0.5 - margin_pix)
    ok &= (y >= margin_pix - 0.5) & (y <= ny - 0.5 - margin_pix)
    xi = np.clip(np.round(x).astype(int), 0, nx - 1)
    yi = np.clip(np.round(y).astype(int), 0, ny - 1)
    ok &= np.isfinite(image.data[yi, xi])
    return ok


# -- cross-match ----------------------------------------------------------------


def _unit(ra, dec):
    r, d = np.radians(ra), np.radians(dec)
    return np.stack([np.cos(d) * np.cos(r), np.cos(d) * np.sin(r), np.sin(d)], -1)


def separations_arcsec(ra1, dec1, ra2, dec2):
    """(n1, n2) angular separations in arcsec (Vincenty-free: the chord's
    arcsine, exact for the small angles a cross-match uses)."""
    a, b = _unit(ra1, dec1), _unit(ra2, dec2)
    chord = np.linalg.norm(a[:, None, :] - b[None, :, :], axis=-1)
    return np.degrees(2.0 * np.arcsin(np.clip(chord / 2.0, 0.0, 1.0))) * 3600.0


def crossmatch(src, cat, radius_arcsec):
    """One-to-one pairs `(i_src, i_cat, sep_arcsec)` within the radius, the
    closest pair first."""
    if not len(src) or not len(cat):
        return np.zeros(0, int), np.zeros(0, int), np.zeros(0)
    sep = separations_arcsec(src.ra, src.dec, cat.ra, cat.dec)
    i, j = np.nonzero(sep <= radius_arcsec)
    order = np.lexsort((j, i, sep[i, j]))
    used_i, used_j, out = set(), set(), []
    for k in order:
        a, b = int(i[k]), int(j[k])
        if a in used_i or b in used_j:
            continue
        used_i.add(a)
        used_j.add(b)
        out.append((a, b, float(sep[a, b])))
    if not out:
        return np.zeros(0, int), np.zeros(0, int), np.zeros(0)
    a, b, s = zip(*out)
    return np.array(a), np.array(b), np.array(s)


def _summary(x):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if not x.size:
        return None
    return {
        "n": int(x.size),
        "median": float(np.median(x)),
        "mean": float(np.mean(x)),
        "sigma_mad": float(MAD_TO_SIGMA * np.median(np.abs(x - np.median(x)))),
        "p16": float(np.percentile(x, 16)),
        "p84": float(np.percentile(x, 84)),
    }


def compare(src, cat, image_freq_hz, radius_arcsec=10.0, alpha=-0.7):
    """A catalogue's record: matches, offsets (image minus catalogue,
    arcsec, RA times cos Dec) and flux ratios (image over the catalogue's
    flux scaled to the image frequency with spectral index `alpha`)."""
    a, b, sep = crossmatch(src, cat, radius_arcsec)
    dra = (src.ra[a] - cat.ra[b] + 180.0) % 360.0 - 180.0
    dra = dra * np.cos(np.radians(cat.dec[b])) * 3600.0
    ddec = (src.dec[a] - cat.dec[b]) * 3600.0
    scale = (image_freq_hz / cat.freq_hz) ** alpha if image_freq_hz else 1.0
    ratio = src.flux[a] / (cat.flux[b] * scale)
    matches = [
        {
            "ra_deg": float(src.ra[i]),
            "dec_deg": float(src.dec[i]),
            "flux_jy": float(src.flux[i]),
            "catalogue_ra_deg": float(cat.ra[j]),
            "catalogue_dec_deg": float(cat.dec[j]),
            "catalogue_flux_jy": float(cat.flux[j]),
            "separation_arcsec": float(s),
            "offset_ra_arcsec": float(x),
            "offset_dec_arcsec": float(y),
            "flux_ratio": float(r),
        }
        for i, j, s, x, y, r in zip(a, b, sep, dra, ddec, ratio, strict=True)
    ]
    return {
        "catalogue": cat.name,
        "file": cat.path,
        "catalogue_freq_hz": cat.freq_hz,
        "catalogue_sources_in_image": len(cat),
        "matched": len(a),
        "radius_arcsec": float(radius_arcsec),
        "spectral_index": float(alpha),
        "flux_scale_to_image": float(scale),
        "offset_ra_arcsec": _summary(dra),
        "offset_dec_arcsec": _summary(ddec),
        "separation_arcsec": _summary(sep),
        "flux_ratio": _summary(ratio),
        "matches": matches,
    }


def qa(
    image,
    *,
    residual=None,
    sources=None,
    catalogues=(),
    radius_arcsec=10.0,
    alpha=-0.7,
    thresh_isl=3.0,
    thresh_pix=5.0,
    freq_hz=None,
):
    """The QA record of one image. `catalogues`: (survey, path) pairs;
    `sources`: a PyBDSF source list instead of rang's island finder."""
    img = read_image(image)
    freq = float(freq_hz or img.freq_hz or 0.0) or None
    rms_from = residual if residual is not None else image
    rms = robust_rms(read_image(residual).data if residual is not None else img.data)
    finite = img.data[np.isfinite(img.data)]
    peak = float(finite.max()) if finite.size else None
    if sources is not None:
        src = read_pybdsf(sources, freq)
        finder = {"from": "pybdsf", "file": str(sources)}
    else:
        src = find_sources(img, rms, thresh_isl, thresh_pix)
        finder = {"from": "rang", "thresh_isl": thresh_isl, "thresh_pix": thresh_pix}
    keep = in_image(img, src.ra, src.dec)
    src = _subset(src, keep)
    out = {
        "image": str(image),
        "frequency_hz": freq,
        "beam_deg": img.beam_deg,
        "rms_jy": rms,
        "rms_from": str(rms_from),
        "peak_jy": peak,
        "dynamic_range": None if not rms or peak is None else peak / rms,
        "sources": {**finder, "count": len(src)},
        "catalogues": [],
    }
    for survey, path in catalogues:
        cat = read_catalogue(path, survey)
        cat = _subset(cat, in_image(img, cat.ra, cat.dec))
        if freq is None:
            raise ValueError(
                f"{image}: no frequency axis or RESTFRQ; give --freq to scale fluxes"
            )
        out["catalogues"].append(compare(src, cat, freq, radius_arcsec, alpha))
    return out


def _subset(cat, keep):
    out = Catalogue(
        cat.name, cat.freq_hz, cat.ra[keep], cat.dec[keep], cat.flux[keep],
        cat.flux_err[keep], cat.path,
    )  # fmt: skip
    for extra in ("peak", "npix"):
        if hasattr(cat, extra):
            setattr(out, extra, getattr(cat, extra)[keep])
    return out


def summary(rec):
    """The QA record without its per-source lists: what a receipt keeps
    (`qa.summary` in `<image>.qa.rang-receipt.json`) and what the MCP tool
    returns unless asked for the matches."""
    out = {k: v for k, v in rec.items() if k != "catalogues"}
    out["catalogues"] = [
        {k: v for k, v in c.items() if k != "matches"} for c in rec["catalogues"]
    ]
    return out


def main(argv=None, options=None, pinned=None):
    """`rang-core qa`. With `options` (core_cli's `--receipt` and
    `--no-receipt`), a receipt is written beside the JSON, as
    `<stem>.qa.rang-receipt.json`, with the record's `summary` under
    `qa`."""
    p = argparse.ArgumentParser(
        prog="rang-core qa",
        description=(
            "An image's astrometry and flux scale against RACS, NVSS and SUMSS "
            "catalogue files (issue #394): offsets, flux ratios, rms and DR as JSON."
        ),
    )
    p.add_argument("image", help="the restored image (FITS, Jy/beam)")
    p.add_argument(
        "--residual", help="the residual image, for the rms (default: the image's)"
    )
    p.add_argument(
        "--sources",
        help="a PyBDSF source list (FITS, CSV or .srl) instead of rang's finder",
    )
    for key, s in SURVEYS.items():
        p.add_argument(
            f"--{key}",
            action="append",
            default=[],
            metavar="FILE",
            help=f"a {s.name} catalogue file (VizieR TSV/CSV/FITS/VOTable or CASDA)",
        )
    p.add_argument(
        "--radius", type=float, default=10.0, help="match radius, arcsec (default 10)"
    )
    p.add_argument(
        "--alpha",
        type=float,
        default=-0.7,
        help="spectral index for the flux scale (default -0.7)",
    )
    p.add_argument(
        "--thresh-isl",
        type=float,
        default=3.0,
        help="island threshold, rms (default 3)",
    )
    p.add_argument(
        "--thresh-pix", type=float, default=5.0, help="peak threshold, rms (default 5)"
    )
    p.add_argument(
        "--freq", type=float, help="the image frequency in Hz (default from its header)"
    )
    p.add_argument("--out", help="the JSON file (default <image stem>.qa.json)")
    p.add_argument(
        "--no-matches",
        action="store_true",
        help="leave the per-match list out of the JSON",
    )
    args = p.parse_args(argv)
    cats = [(k, f) for k in SURVEYS for f in getattr(args, k)]
    out = Path(args.out) if args.out else Path(args.image).with_suffix(".qa.json")
    finish = _receipt(argv, args, cats, out, options, pinned)
    try:
        rec = qa(
            args.image, residual=args.residual, sources=args.sources, catalogues=cats,
            radius_arcsec=args.radius, alpha=args.alpha, thresh_isl=args.thresh_isl,
            thresh_pix=args.thresh_pix, freq_hz=args.freq,
        )  # fmt: skip
    except (OSError, ValueError) as exc:
        finish(2, None)
        # `rang-core` returns 0 unless a command exits (`core_cli.main`).
        raise SystemExit(f"rang-core qa: {exc}") from exc
    kept = summary(rec)
    if args.no_matches:
        rec = kept
    out.write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8", newline="\n")
    finish(0, kept)
    for c in rec["catalogues"]:
        ra, dec, fr = c["offset_ra_arcsec"], c["offset_dec_arcsec"], c["flux_ratio"]
        line = f"{c['catalogue']}: {c['matched']} of {c['catalogue_sources_in_image']} matched"
        if c["matched"]:
            line += (
                f'; offset RA {ra["median"]:+.2f}" Dec {dec["median"]:+.2f}"; '
                f"flux ratio {fr['median']:.3f}"
            )
        print(line)
    print(f"wrote {out}")
    return 0


def _receipt(argv, args, cats, out, options, pinned):
    """The receipt writer of one `rang-core qa` call (`finish(code,
    summary)`), or a no-op without core_cli's options or with
    `--no-receipt`."""
    if options is None or options.get("no_receipt"):
        return lambda code, kept: None
    from .core_cli import Receipt, default_receipt

    paths = [args.image, args.residual, args.sources, *(f for _, f in cats), str(out)]
    receipt = Receipt(["rang-core", "qa", *argv], "qa", None, paths, pinned)

    def finish(code, kept):
        path = options.get("receipt") or default_receipt(out.with_suffix(""), "qa")
        receipt.write(path, code, extra={"qa": kept})

    return finish


__all__ = [
    "SURVEYS",
    "Catalogue",
    "compare",
    "crossmatch",
    "find_sources",
    "main",
    "qa",
    "read_catalogue",
    "read_image",
    "read_pybdsf",
    "robust_rms",
    "separations_arcsec",
    "summary",
]
