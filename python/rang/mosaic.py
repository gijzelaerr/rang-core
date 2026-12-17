# SPDX-License-Identifier: MIT
"""Primary-beam correction and a linear mosaic of restored images (issue
#168): `rang-core pbcor` and `rang-core mosaic`, the same functions for
notebooks. Moved from examples/gc-mosaic/gc_mosaic.py (the Galactic Centre
tutorial), whose outputs these are, unchanged.

Inputs are gemclean's (or WSClean's) restored images, not corrected for the
primary beam. The beam is the Stokes I power beam at the image's frequency,
azimuthally averaged, as Heywood et al. (2022, ApJ 925, 165) did with eidos:

- `katbeam` (default): SARAO's model for the image's MeerKAT band, read
  through the `beam` extra (`pip install 'rang-core[beam]'`), averaged over
  72 angles; the model is chosen from the image frequency by
  `rang.meerkat.katbeam_model` (`band` overrides); S band has no katbeam
  model and is refused. Outside its table katbeam uses the beam of the
  table's edge frequency;
- `mauch`: the analytic cosine beam of Mauch et al. (2020, ApJ 888, 61),
  eq. 3, theta_pb = 57.5' (nu / 1.5 GHz)^-1.

Pixels where the beam is below `cutoff` are blanked. The mosaic weights
every pointing by its beam squared (equal noise per pointing assumed):
M = sum(B_i I_i) / sum(B_i^2), with I_i the uncorrected image. Noise
weighting and a common restoring beam (#140) are not done; the restoring
beam recorded is the widest input's, and inputs whose beam areas differ by
more than BEAM_AREA_TOLERANCE get a MosaicWarning and a header COMMENT
(issue #561): integrated flux densities are then biased.
"""

import argparse
import json
import sys
import warnings
from pathlib import Path

import numpy as np
from astropy import units as u
from astropy.coordinates import SkyCoord
from astropy.io import fits
from astropy.wcs import WCS
from scipy.ndimage import map_coordinates


class MosaicError(ValueError):
    """An input or beam this module cannot use (exit 2 on the command line)."""


class MosaicWarning(UserWarning):
    """A mosaic that was made, with a caveat (printed by the command)."""


# Issue #561: input restoring-beam areas (BMAJ x BMIN) that differ by more
# than this fraction bias integrated flux densities on the mosaic.
BEAM_AREA_TOLERANCE = 0.05


# --- the beam -------------------------------------------------------------


def beam_mauch(r_deg, freq_mhz):
    """Mauch et al. (2020) eq. 3: the Stokes I power beam at radius r."""
    theta_pb = (57.5 / 60.0) * (1500.0 / freq_mhz)  # degrees
    x = 1.189 * np.asarray(r_deg, dtype=float) / theta_pb
    with np.errstate(divide="ignore", invalid="ignore"):
        amp = np.cos(np.pi * x) / (1.0 - 4.0 * x * x)
    amp = np.where(np.isclose(4.0 * x * x, 1.0), np.pi / 4.0, amp)
    return amp * amp


def katbeam_name(freq_mhz, band=None):
    """The katbeam model for `band`, else for the band holding `freq_mhz`."""
    from rang.meerkat import katbeam_model

    try:
        return katbeam_model(band, chan_freq=[freq_mhz * 1e6])
    except ValueError as err:
        raise MosaicError(f"{err}; use --beam mauch") from err


def beam_katbeam(r_deg, freq_mhz, n_angles=72, band=None):
    """katbeam's Stokes I beam, averaged over n_angles position angles."""
    try:
        from katbeam import JimBeam
    except ImportError as err:
        raise MosaicError(
            "katbeam is not installed: pip install 'rang-core[beam]', "
            "or use --beam mauch"
        ) from err
    beam = JimBeam(katbeam_name(freq_mhz, band))
    r = np.asarray(r_deg, dtype=float)
    total = np.zeros_like(r)
    for phi in np.linspace(0.0, 2.0 * np.pi, n_angles, endpoint=False):
        total += beam.I(r * np.cos(phi), r * np.sin(phi), freq_mhz)
    return total / n_angles


def beam_function(name, band=None):
    """The radial power beam B(r_deg, freq_mhz), tabulated for speed; `band`
    picks katbeam's model (None: from the frequency)."""
    if name == "katbeam":

        def exact(r_deg, freq_mhz):
            return beam_katbeam(r_deg, freq_mhz, band=band)

    else:
        exact = {"mauch": beam_mauch}[name]

    grid = np.linspace(0.0, 3.0, 3001)  # 3.6 arcsec steps out to 3 deg
    table_cache: dict[float, np.ndarray] = {}

    def tabulated(r_deg, freq_mhz):
        if np.ndim(freq_mhz) == 0:
            key = float(freq_mhz)
            table = table_cache.get(key)
            if table is None:
                table = exact(grid, freq_mhz)
                table_cache[key] = table
        else:
            table = exact(grid, freq_mhz)
        r = np.asarray(r_deg, dtype=float)
        return np.interp(r, grid, table, right=0.0)

    return tabulated


def cutoff_radius(beam, freq_mhz, cutoff):
    """The first radius (deg) where the beam falls to `cutoff`."""
    grid = np.linspace(0.0, 3.0, 30001)
    below = np.nonzero(beam(grid, freq_mhz) < cutoff)[0]
    if len(below) == 0:
        raise MosaicError(f"the beam never falls below {cutoff} within 3 deg")
    return grid[below[0]]


# --- FITS -----------------------------------------------------------------


def _axis_mhz(header, axis, path):
    """The frequency in MHz of the one pixel of FREQ axis `axis`: CRVAL at
    pixel 1 (CRPIX, CDELT), in the axis's CUNIT (Hz when absent or empty,
    the FITS default for FREQ; issue #559)."""
    unit = str(header.get(f"CUNIT{axis}", "") or "").strip() or "Hz"
    try:
        scale = u.Unit(unit).to(u.MHz)
    except (ValueError, u.UnitConversionError) as err:
        raise MosaicError(
            f"{path}: CUNIT{axis} = {unit!r} is not a frequency unit"
        ) from err
    offset = (1.0 - float(header.get(f"CRPIX{axis}", 1.0))) * float(
        header.get(f"CDELT{axis}", 0.0)
    )
    value = float(header[f"CRVAL{axis}"]) + offset
    return value / 1e6 if unit == "Hz" else value * scale


def read_image(path):
    """The 2-D plane, its celestial WCS, header and frequency in MHz. An
    image with more than one plane (channels or Stokes) is refused: pass
    one plane per file (issue #559)."""
    with fits.open(path) as hdul:
        header = hdul[0].header
        data = np.asarray(hdul[0].data, dtype=np.float64)
    if data.ndim < 2:
        raise MosaicError(f"{path}: no 2-D image in the primary HDU")
    if data.ndim > 2:
        extra = data.shape[:-2]
        if int(np.prod(extra)) != 1:
            raise MosaicError(
                f"{path}: {data.ndim - 2} axes beyond the image with shape "
                f"{extra}: one plane per file (one channel, one Stokes)"
            )
        data = data.reshape(data.shape[-2:])
    freq = None
    for axis in range(1, header.get("NAXIS", 0) + 1):
        if str(header.get(f"CTYPE{axis}", "")).upper().startswith("FREQ"):
            freq = _axis_mhz(header, axis, path)
    if freq is None and "RESTFRQ" in header:
        freq = float(header["RESTFRQ"]) / 1e6  # Hz by the FITS standard
    wcs = WCS(header).celestial
    return data, wcs, header, freq


def pointing_centre(wcs):
    """The image's reference position, the phase (= pointing) centre."""
    lon, lat = wcs.wcs.crval
    frame = "galactic" if wcs.wcs.ctype[0].startswith("GLON") else "icrs"
    return SkyCoord(lon * u.deg, lat * u.deg, frame=frame).icrs


def separation_deg(wcs, centre, rows, cols):
    """Angular distance (deg) of pixels (rows, cols) from `centre`."""
    world = wcs.pixel_to_world(cols, rows)
    return world.icrs.separation(centre).deg


def restoring_beam(header):
    keys = ("BMAJ", "BMIN", "BPA")
    return {k: header[k] for k in keys if k in header}


def beam_area_spread(beams):
    """max/min - 1 of the restoring-beam areas BMAJ x BMIN of `beams` (the
    `restoring_beam` records that have both), or None for fewer than two."""
    areas = [
        float(b["BMAJ"]) * float(b["BMIN"])
        for b in beams
        if "BMAJ" in b and "BMIN" in b
    ]
    if len(areas) < 2 or min(areas) <= 0:
        return None
    return max(areas) / min(areas) - 1.0


# --- pbcor ----------------------------------------------------------------


def pbcor(
    image_path, out_path, beam_name="katbeam", cutoff=0.5, freq_mhz=None, band=None
):
    """Divide one image by the beam; blank below `cutoff`; write it and B."""
    plane, wcs, header, freq = read_image(image_path)
    freq = freq_mhz or freq
    if freq is None:
        raise MosaicError(f"{image_path}: no FREQ axis; pass --freq-mhz")
    beam = beam_function(beam_name, band)
    rows, cols = np.indices(plane.shape)
    b = beam(separation_deg(wcs, pointing_centre(wcs), rows, cols), freq)
    with np.errstate(divide="ignore", invalid="ignore"):
        corrected = np.where(b >= cutoff, plane / b, np.nan)
    out = wcs.to_header()
    out.update(restoring_beam(header))
    out["BUNIT"] = header.get("BUNIT", "JY/BEAM")
    out["HISTORY"] = f"rang pbcor: {beam_name} beam at {freq:.3f} MHz, cutoff {cutoff}"
    fits.writeto(out_path, corrected.astype(np.float32), out, overwrite=True)
    pb_path = Path(out_path).with_name(Path(out_path).stem + "-pb.fits")
    fits.writeto(pb_path, b.astype(np.float32), wcs.to_header(), overwrite=True)
    return corrected, b


# --- mosaic ---------------------------------------------------------------


def _pole_inside(centres, radii):
    """True when a galactic pole lies inside (or on) a pointing's cutoff
    disc (issue #560)."""
    for b in (90.0, -90.0):
        pole = SkyCoord(0.0 * u.deg, b * u.deg, frame="galactic")
        if any(c.separation(pole).deg <= r for c, r in zip(centres, radii)):
            return True
    return False


def output_wcs(inputs, frame, pixel_deg, radii):
    """A grid covering every input out to its cutoff radius: in the
    galactic frame a CAR grid (latitude 0 at the reference), or a SIN grid
    when a galactic pole lies inside a pointing's cutoff disc (issue #560:
    the disc's edge points then miss the pole, its longitudes cover 360 deg
    and a CAR grid is a strip of the whole circle); in icrs a SIN grid."""
    centres = [pointing_centre(w) for _, w, _, _ in inputs]
    ring = np.linspace(0.0, 2.0 * np.pi, 73)
    edge = []
    for c, r in zip(centres, radii):
        pts = c.directional_offset_by(ring * u.rad, r * u.deg)
        edge.append(pts.galactic if frame == "galactic" else pts.icrs)
    polar = frame == "galactic" and _pole_inside(centres, radii)
    if frame == "galactic":
        lon = np.concatenate([e.l.wrap_at(180 * u.deg).deg for e in edge])
        lat = np.concatenate([e.b.deg for e in edge])
        ctype = ["GLON-SIN", "GLAT-SIN"] if polar else ["GLON-CAR", "GLAT-CAR"]
    else:
        lon = np.concatenate([e.ra.deg for e in edge])
        lat = np.concatenate([e.dec.deg for e in edge])
        ctype = ["RA---SIN", "DEC--SIN"]
    # Longitude is circular: a field across the wrap (RA 0h, or l = 180 deg
    # in galactic) takes its edge points within 180 deg of the first
    # pointing, so that the midpoint is the field's (issue #545). Points
    # already within 180 deg keep their values bit for bit.
    first = centres[0].galactic if frame == "galactic" else centres[0]
    ref = first.l.wrap_at(180 * u.deg).deg if frame == "galactic" else first.ra.deg
    lon = np.where(lon - ref > 180.0, lon - 360.0, lon)
    lon = np.where(lon - ref < -180.0, lon + 360.0, lon)
    lon0, lat0 = 0.5 * (lon.min() + lon.max()), 0.5 * (lat.min() + lat.max())
    wcs = WCS(naxis=2)
    wcs.wcs.ctype = ctype
    wcs.wcs.crval = [lon0 % 360.0, 0.0 if frame == "galactic" and not polar else lat0]
    wcs.wcs.cdelt = [-pixel_deg, pixel_deg]
    wcs.wcs.crpix = [1.0, 1.0]
    # place every edge point at a positive pixel, with a 2-pixel margin
    sky = (
        SkyCoord(lon * u.deg, lat * u.deg, frame="galactic")
        if frame == "galactic"
        else SkyCoord(lon * u.deg, lat * u.deg, frame="icrs")
    )
    x, y = wcs.world_to_pixel(sky)
    wcs.wcs.crpix = [2.0 - x.min() + 1.0, 2.0 - y.min() + 1.0]
    nx = int(np.ceil(x.max() - x.min())) + 5
    ny = int(np.ceil(y.max() - y.min())) + 5
    return wcs, (ny, nx)


def mosaic(
    out_path,
    image_paths,
    beam_name="katbeam",
    cutoff=0.5,
    frame="galactic",
    pixel_arcsec=None,
    chunk=512,
    band=None,
):
    """Beam-squared-weighted linear mosaic of uncorrected images."""
    inputs = [read_image(p) for p in image_paths]
    for path, (_, _, _, freq) in zip(image_paths, inputs):
        if freq is None:
            raise MosaicError(f"{path}: no FREQ axis in the header")
    beam = beam_function(beam_name, band)
    radii = [cutoff_radius(beam, f, cutoff) for _, _, _, f in inputs]
    if pixel_arcsec is None:
        pixel_deg = min(abs(w.wcs.cdelt[0]) for _, w, _, _ in inputs)
    else:
        pixel_deg = pixel_arcsec / 3600.0
    wcs, shape = output_wcs(inputs, frame, pixel_deg, radii)
    num = np.zeros(shape)
    den = np.zeros(shape)
    for (plane, w, _, freq), radius in zip(inputs, radii):
        centre = pointing_centre(w)
        # this input's footprint in output pixels
        ring = centre.directional_offset_by(
            np.linspace(0, 2 * np.pi, 73) * u.rad, radius * u.deg
        )
        xs, ys = wcs.world_to_pixel(ring)
        x0, x1 = (
            max(int(np.floor(xs.min())), 0),
            min(int(np.ceil(xs.max())) + 1, shape[1]),
        )
        y0, y1 = (
            max(int(np.floor(ys.min())), 0),
            min(int(np.ceil(ys.max())) + 1, shape[0]),
        )
        for r0 in range(y0, y1, chunk):
            r1 = min(r0 + chunk, y1)
            rows, cols = np.mgrid[r0:r1, x0:x1]
            world = wcs.pixel_to_world(cols, rows)
            b = beam(world.icrs.separation(centre).deg, freq)
            ix, iy = w.world_to_pixel(world)
            value = map_coordinates(
                plane, [iy.ravel(), ix.ravel()], order=1, cval=np.nan
            ).reshape(rows.shape)
            use = (b >= cutoff) & np.isfinite(value)
            num[r0:r1, x0:x1] += np.where(use, b * value, 0.0)
            den[r0:r1, x0:x1] += np.where(use, b * b, 0.0)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(den > 0, num / den, np.nan)
    header = wcs.to_header()
    beams = [restoring_beam(h) for _, _, h, _ in inputs]
    if all("BMAJ" in b for b in beams):
        widest = max(beams, key=lambda b: b["BMAJ"])
        header.update(widest)
        header["COMMENT"] = "BMAJ/BMIN/BPA: the widest input restoring beam"
    spread = beam_area_spread(beams)
    if spread is not None and spread > BEAM_AREA_TOLERANCE:
        # Issue #561: the planes are combined at their own resolutions (no
        # common beam, #140), so sum(pixels) / header beam area is biased
        # where the inputs' beam areas differ; peak brightness of an
        # unresolved source is kept.
        text = (
            f"input restoring-beam areas differ by up to {100 * spread:.1f} % "
            f"(more than {100 * BEAM_AREA_TOLERANCE:.0f} %); the inputs are "
            "combined at their own resolutions, so integrated flux densities "
            "measured on the mosaic with its header beam are biased by up to that "
            "much (peak brightness of unresolved sources is not); convolve the "
            "inputs to a common beam first"
        )
        header["COMMENT"] = "issue #561: " + text
        warnings.warn(text, MosaicWarning, stacklevel=2)
    header["BUNIT"] = "JY/BEAM"
    header["HISTORY"] = (
        f"rang mosaic: {len(inputs)} pointings, {beam_name} beam, "
        f"cutoff {cutoff}, weights B^2"
    )
    fits.writeto(out_path, out.astype(np.float32), header, overwrite=True)
    weight_path = Path(out_path).with_name(Path(out_path).stem + "-weight.fits")
    fits.writeto(weight_path, den.astype(np.float32), wcs.to_header(), overwrite=True)
    return out, den, wcs


# --- the image stage's primary-beam products (issue #166) ----------------------


def pb_images(prefix, beam_name="katbeam", limit=0.005, band=None):
    """`<base>-pb.fits` (the power beam) and `<base>-image-pb.fits` (the
    restored image divided by it, NaN where the beam is below `limit`, as
    WSClean's -primary-beam-limit) for each restored image GeMClean wrote at
    `prefix`: `<prefix>-image.fits`, `<prefix>-NNNN-image.fits` and
    `<prefix>-MFS-image.fits`. A channel's beam is at its CRVAL3; the MFS
    beam is the channels' beams averaged with their imaging weights
    (WSCIMGWG), else the beam at the MFS frequency. The beam is
    azimuthally averaged (`beam_function`), which stands for the
    parallactic-angle average of a long track; the files keep the image's
    header. Returns {file name: beam source} of what it wrote."""
    prefix = Path(prefix)
    beam = beam_function(beam_name, band)
    restored = sorted(prefix.parent.glob(prefix.name + "-*image.fits"))
    restored = [
        p
        for p in restored
        if p.name == f"{prefix.name}-image.fits"
        or p.name[len(prefix.name) + 1 :] in ("MFS-image.fits",)
        or (
            p.name[len(prefix.name) + 1 : len(prefix.name) + 5].isdigit()
            and p.name.endswith("-image.fits")
            and len(p.name) == len(prefix.name) + len("-0000-image.fits")
        )
    ]
    beams, weights, out = {}, {}, {}
    sep_cache: dict[tuple[tuple[int, ...], str], np.ndarray] = {}

    def plane_beam(path):
        plane, wcs, header, freq = read_image(path)
        if freq is None:
            raise MosaicError(f"{path}: no FREQ axis for the primary beam")
        wcs_key = (plane.shape, wcs.to_header_string())
        sep = sep_cache.get(wcs_key)
        if sep is None:
            rows, cols = np.indices(plane.shape)
            sep = separation_deg(wcs, pointing_centre(wcs), rows, cols)
            sep_cache[wcs_key] = sep
        b = beam(sep, freq)
        return plane, header, b, freq

    mfs = [p for p in restored if p.name.endswith("-MFS-image.fits")]
    for path in [p for p in restored if p not in mfs] + mfs:
        base = path.name[: -len("-image.fits")]
        plane, header, b, freq = plane_beam(path)
        source = f"{beam_name} at {freq:.3f} MHz"
        if path in mfs and beams:
            total = sum(weights.values())
            if total > 0:
                b = sum(weights[k] * beams[k] for k in beams) / total
                source = f"{beam_name}, {len(beams)} channel beams weighted by WSCIMGWG"
        elif path not in mfs:
            beams[base] = b
            weights[base] = float(header.get("WSCIMGWG", 1.0))
        with np.errstate(divide="ignore", invalid="ignore"):
            corrected = np.where(b >= limit, plane / b, np.nan)
        with fits.open(path) as hdul:
            shape, cards = hdul[0].data.shape, hdul[0].header.copy()
        pb_header = cards.copy()
        pb_header["BUNIT"] = ""
        pb_header["HISTORY"] = f"rang primary beam (issue #166): {source}"
        cards["HISTORY"] = (
            f"rang primary-beam corrected (issue #166): {source}, limit {limit}"
        )
        pb_path = path.with_name(base + "-pb.fits")
        fits.writeto(
            pb_path, b.reshape(shape).astype(np.float32), pb_header, overwrite=True
        )
        corrected_path = path.with_name(base + "-image-pb.fits")
        fits.writeto(
            corrected_path,
            corrected.reshape(shape).astype(np.float32),
            cards,
            overwrite=True,
        )
        out[pb_path.name] = source
        out[corrected_path.name] = source
    return out


def _mad_rms(plane):
    """1.4826 x the median absolute deviation of the finite values."""
    v = plane[np.isfinite(plane)]
    if v.size == 0:
        return np.nan
    return 1.4826 * float(np.median(np.abs(v - np.median(v))))


def _channel_paths(prefix, kind):
    """`<prefix>-NNNN-<kind>.fits` in channel order."""
    n = len(prefix.name)
    return sorted(
        p
        for p in prefix.parent.glob(prefix.name + "-*-" + kind + ".fits")
        if len(p.name) == n + len("-0000-") + len(kind) + len(".fits")
        and p.name[n + 1 : n + 5].isdigit()
    )


def spectral_index(apparent, corrected, sigma, nu, nu0, mask):
    """Per-pixel weighted least squares of ln(corrected) on ln(nu/nu0).

    `apparent` and `corrected` are (nchan, ny, nx), `sigma` the channels'
    residual rms, `mask` the (ny, nx) pixels to fit. A channel counts where
    `corrected` is finite and positive and `apparent` exceeds 3 sigma; its
    weight is (apparent / sigma)^2, the inverse variance of ln S. Returns
    alpha and its formal standard error, NaN where fewer than three channels
    count (issue #167, research/pb-alpha-167.md)."""
    sigma = np.asarray(sigma, dtype=float)[:, None, None]
    x = np.log(np.asarray(nu, dtype=float) / nu0)[:, None, None]
    with np.errstate(divide="ignore", invalid="ignore"):
        use = (
            mask[None]
            & np.isfinite(corrected)
            & (corrected > 0)
            & np.isfinite(apparent)
            & (apparent > 3.0 * sigma)
        )
        w = np.where(use, (apparent / sigma) ** 2, 0.0)
        y = np.where(use, np.log(np.where(use, corrected, 1.0)), 0.0)
        sw = w.sum(0)
        sx = (w * x).sum(0)
        sy = (w * y).sum(0)
        sxx = (w * x * x).sum(0)
        sxy = (w * x * y).sum(0)
        det = sw * sxx - sx * sx
        alpha = (sw * sxy - sx * sy) / det
        error = np.sqrt(sw / det)
    bad = (use.sum(0) < 3) | ~(det > 0)
    alpha[bad] = np.nan
    error[bad] = np.nan
    return alpha, error


def alpha_pb(prefix, limit=0.005, snr=10.0):
    """`<prefix>-alpha-pb.fits` and `<prefix>-alpha-pb-error.fits` from the
    beam-corrected channel images `pb_images` wrote (issue #167,
    research/pb-alpha-167.md): `spectral_index` over the channels where the
    beam is at least `limit`, on the pixels where the MFS apparent image is
    at least `snr` times the MFS residual rms; nu0 is the MFS frequency.
    Returns {file name: description} of what it wrote."""
    prefix = Path(prefix)
    images = _channel_paths(prefix, "image")
    if len(images) < 2:
        raise MosaicError(f"{prefix}: alpha needs two or more channel images")
    planes, corrected, sigma, nu = [], [], [], []
    for path in images:
        base = path.name[: -len("-image.fits")]
        plane, _, _, freq = read_image(path)
        if freq is None:
            raise MosaicError(f"{path}: no FREQ axis for the spectral index")
        beam_path = path.with_name(base + "-pb.fits")
        residual_path = path.with_name(base + "-residual.fits")
        for need in (beam_path, residual_path):
            if not need.is_file():
                raise MosaicError(f"{need.name} is missing (needs pb_images)")
        b = read_image(beam_path)[0]
        with np.errstate(divide="ignore", invalid="ignore"):
            corrected.append(np.where(b >= limit, plane / b, np.nan))
        planes.append(plane)
        sigma.append(_mad_rms(read_image(residual_path)[0]))
        nu.append(freq)
    mfs = prefix.with_name(prefix.name + "-MFS-image.fits")
    mfs_residual = prefix.with_name(prefix.name + "-MFS-residual.fits")
    if not (mfs.is_file() and mfs_residual.is_file()):
        raise MosaicError(f"{mfs.name} or its residual is missing")
    mfs_plane, _, _, nu0 = read_image(mfs)
    if nu0 is None:
        raise MosaicError(f"{mfs}: no FREQ axis for the spectral index")
    mask = mfs_plane >= snr * _mad_rms(read_image(mfs_residual)[0])
    alpha, error = spectral_index(
        np.array(planes), np.array(corrected), sigma, nu, nu0, mask
    )
    with fits.open(mfs) as hdul:
        shape, cards = hdul[0].data.shape, hdul[0].header.copy()
    cards["BUNIT"] = ""
    cards["HISTORY"] = (
        f"rang spectral index (issue #167): ln I_pb on ln(nu/{nu0:.3f} MHz), "
        f"{len(images)} channels, beam limit {limit}, MFS snr {snr}"
    )
    out = {}
    for suffix, value, what in (
        ("-alpha-pb.fits", alpha, "spectral index, beam corrected"),
        ("-alpha-pb-error.fits", error, "its formal standard error"),
    ):
        path = prefix.with_name(prefix.name + suffix)
        fits.writeto(
            path, value.reshape(shape).astype(np.float32), cards, overwrite=True
        )
        out[path.name] = what
    return out


# --- command line ---------------------------------------------------------

BAND_HELP = (
    "katbeam's model: MeerKAT band L or UHF (S has none); default: the band "
    "holding the image frequency, L in the 856-1088 MHz overlap"
)


def pbcor_main(argv):
    """`rang-core pbcor IMAGE OUT`."""
    p = argparse.ArgumentParser(
        prog="rang-core pbcor",
        description="Divide a restored image by the primary beam (Stokes I, "
        "azimuthally averaged); write OUT and OUT-pb.fits (the beam).",
    )
    p.add_argument("image", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--beam", choices=["katbeam", "mauch"], default="katbeam")
    p.add_argument("--cutoff", type=float, default=0.5, help="blank below (0.5)")
    p.add_argument("--freq-mhz", type=float, default=None)
    p.add_argument("--band", choices=["L", "UHF", "S"], default=None, help=BAND_HELP)
    args = p.parse_args(argv)
    try:
        corrected, _ = pbcor(
            args.image, args.out, args.beam, args.cutoff, args.freq_mhz, args.band
        )
    except (MosaicError, OSError) as exc:
        print(f"rang-core pbcor: refused\n{exc}", file=sys.stderr)
        raise SystemExit(2) from None
    record = {
        "out": str(args.out),
        "pb": str(args.out.with_name(args.out.stem + "-pb.fits")),
        "pixels_kept": int(np.count_nonzero(np.isfinite(corrected))),
    }
    print(json.dumps(record))
    return record


def mosaic_main(argv):
    """`rang-core mosaic OUT IMAGE...`."""
    m = argparse.ArgumentParser(
        prog="rang-core mosaic",
        description="Beam-squared-weighted linear mosaic of restored images "
        "(sum B I / sum B^2); write OUT and OUT-weight.fits (sum B^2).",
    )
    m.add_argument("out", type=Path)
    m.add_argument("images", type=Path, nargs="+")
    m.add_argument("--beam", choices=["katbeam", "mauch"], default="katbeam")
    m.add_argument("--cutoff", type=float, default=0.5, help="drop below (0.5)")
    m.add_argument("--frame", choices=["galactic", "icrs"], default="icrs")
    m.add_argument("--pixel-arcsec", type=float, default=None)
    m.add_argument("--band", choices=["L", "UHF", "S"], default=None, help=BAND_HELP)
    args = m.parse_args(argv)
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", MosaicWarning)
            _, den, _ = mosaic(
                args.out,
                args.images,
                args.beam,
                args.cutoff,
                args.frame,
                args.pixel_arcsec,
                band=args.band,
            )
    except (MosaicError, OSError) as exc:
        print(f"rang-core mosaic: refused\n{exc}", file=sys.stderr)
        raise SystemExit(2) from None
    said = []
    for w in caught:
        if issubclass(w.category, MosaicWarning):
            said.append(str(w.message))
            print(f"rang-core mosaic: warning: {w.message}", file=sys.stderr)
        else:
            warnings.showwarning(w.message, w.category, w.filename, w.lineno)
    record = {
        "out": str(args.out),
        "weight": str(args.out.with_name(args.out.stem + "-weight.fits")),
        "shape": [int(den.shape[0]), int(den.shape[1])],
        "pixels_with_data": int(np.count_nonzero(den)),
        **({"warnings": said} if said else {}),
    }
    print(json.dumps(record))
    return record
