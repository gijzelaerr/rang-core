# SPDX-License-Identifier: MIT
"""Step L10 (#171): one FITS cube from GeMClean's per-channel images
(research/spectral-line-scope.md section 3; gate note
research/l1-line-gate.md).

`gemclean -channels-out n` without `-join-channels` writes one file per
channel (`<name>-0000-image.fits`, ...), as WSClean does. Cube tools (CARTA,
SoFiA-2, spectral-cube) want one file with NAXIS3 = n. `assemble` stacks
the planes unchanged (each plane's bytes are the per-channel file's) and
writes

- the spectral axis from the planes' CRVAL3 (evenly spaced, or refused);
- SPECSYS from `specsys` or the Measurement Set's MEAS_FREQ_REF (GeMClean
  writes TOPOCENT whatever the frame, issue #525), and RESTFRQ;
- per-plane restoring beams as CASA's BEAMS binary table (CASAMBM = T)
  when they differ, else BMAJ, BMIN and BPA in the primary header;
- optionally a radio velocity axis (VRAD, CARACal's `freq_to_vel`), the
  Stokes axis dropped (`remove_stokes_axis`) and channels that are all
  zero blanked to NaN (CARACal blanks empty channels after stacking).

Clean-room from the FITS standard (Greisen et al. 2006 for spectral axes),
CASA's documented BEAMS table and CARACal 1.2.2's configuration keys.
"""

import re
from pathlib import Path

import numpy as np

C_LIGHT = 299792458.0
HI_REST_HZ = 1.420405752e9
SPECSYS = {1: "LSRK", 3: "BARYCENT", 5: "TOPOCENT"}
KINDS = ("image", "residual", "model", "psf", "dirty")
# Planes whose spacing differs from the first by more than this fraction of
# a channel are refused (a FITS linear axis cannot hold them).
SPACING_TOLERANCE = 1e-6


class CubeError(Exception):
    """The cube cannot be assembled: the message says why."""


def channel_files(name, kind="image"):
    """GeMClean's per-channel files of `kind` for `-name name`, in channel
    order: `<name>-NNNN-<kind>.fits`."""
    name = Path(name)
    pattern = re.compile(rf"{re.escape(name.name)}-(\d{{4}})-{re.escape(kind)}\.fits")
    found = []
    for path in name.parent.glob(f"{name.name}-*-{kind}.fits"):
        m = pattern.fullmatch(path.name)
        if m:
            found.append((int(m.group(1)), path))
    found.sort()
    numbers = [n for n, _ in found]
    if numbers and numbers != list(range(len(numbers))):
        raise CubeError(f"{name}-NNNN-{kind}.fits: channels {numbers} are not 0..n-1")
    return [p for _, p in found]


def specsys_of_ms(ms):
    """SPECSYS for the spectral window of `ms`'s first row."""
    from . import core_ms

    with core_ms.open_table(ms) as t:
        ddid = int(t.getcol("DATA_DESC_ID", 0, 1)[0])
    with core_ms.open_table(Path(ms) / "DATA_DESCRIPTION") as dd:
        spw = int(dd.getcol("SPECTRAL_WINDOW_ID")[ddid])
    with core_ms.open_table(Path(ms) / "SPECTRAL_WINDOW") as sw:
        code = int(sw.getcol("MEAS_FREQ_REF", spw, 1)[0])
    if code not in SPECSYS:
        raise CubeError(f"{ms}: MEAS_FREQ_REF {code} has no FITS SPECSYS here")
    return SPECSYS[code]


def _beam(header):
    keys = ("BMAJ", "BMIN", "BPA")
    if all(k in header for k in keys):
        return tuple(float(header[k]) for k in keys)
    return None


def assemble(
    files,
    out,
    specsys=None,
    restfreq_hz=HI_REST_HZ,
    velocity=False,
    drop_stokes=False,
    blank_empty=True,
    overwrite=False,
):
    """Stack the per-channel FITS `files` (channel order) into `out`.
    Returns {"planes", "blanked", "beams": "common" | "per-plane" | None,
    "specsys"}."""
    from astropy.io import fits

    files = [Path(f) for f in files]
    if not files:
        raise CubeError("no channel files")
    out = Path(out)
    if out.exists() and not overwrite:
        raise CubeError(f"{out} exists; remove it or pass overwrite")
    planes, freqs, beams = [], [], []
    first = None
    for path in files:
        with fits.open(path, memmap=False) as hdul:
            h, data = hdul[0].header, hdul[0].data
            if h.get("NAXIS") != 4 or h.get("CTYPE3") != "FREQ" or h.get("NAXIS3") != 1:
                raise CubeError(f"{path}: not a one-channel image (NAXIS 4, FREQ)")
            if h.get("NAXIS4") != 1:
                raise CubeError(f"{path}: one Stokes plane expected")
            if first is None:
                first = h.copy()
            elif (h["NAXIS1"], h["NAXIS2"]) != (first["NAXIS1"], first["NAXIS2"]):
                raise CubeError(f"{path}: image size differs from {files[0]}")
            for key in ("CRVAL1", "CRVAL2", "CDELT1", "CDELT2", "CTYPE1", "CTYPE2"):
                if h.get(key) != first.get(key):
                    raise CubeError(f"{path}: {key} differs from {files[0]}")
            planes.append(np.array(data[0, 0]))
            freqs.append(float(h["CRVAL3"]))
            beams.append(_beam(h))
    freqs = np.asarray(freqs)
    if len(freqs) > 1:
        step = np.diff(freqs)
        if step[0] == 0 or np.abs(step - step[0]).max() > SPACING_TOLERANCE * abs(
            step[0]
        ):
            raise CubeError(
                "the channel frequencies are not evenly spaced; a FITS cube needs "
                "one channel width"
            )
        width = float((freqs[-1] - freqs[0]) / (len(freqs) - 1))
    else:
        width = float(first.get("CDELT3", 1.0))
    cube = np.stack(planes)  # (nchan, ny, nx), each plane's own bytes
    # An empty plane (all zero or all NaN; `line image` writes no-visibility
    # planes without a beam) is blanked to NaN and excluded from the beam check.
    empty_plane = [not np.any(np.nan_to_num(p, nan=0.0) != 0) for p in planes]
    blanked = []
    if blank_empty:
        blanked = [i for i, e in enumerate(empty_plane) if e]
        for i in blanked:
            cube[i] = np.nan
    header = first.copy()
    nchan = len(planes)
    header["NAXIS3"] = nchan
    header["CRPIX3"] = 1.0
    if velocity:
        header["CTYPE3"] = ("VRAD", "radio velocity")
        header["CRVAL3"] = C_LIGHT * (1 - freqs[0] / restfreq_hz)
        header["CDELT3"] = -C_LIGHT * width / restfreq_hz
        header["CUNIT3"] = "m/s"
    else:
        header["CRVAL3"] = float(freqs[0])
        header["CDELT3"] = width
    header["RESTFRQ"] = (float(restfreq_hz), "Hz")
    specsys = specsys or str(first.get("SPECSYS", "TOPOCENT"))
    header["SPECSYS"] = specsys
    if drop_stokes:
        data = cube
        for key in ("NAXIS4", "CTYPE4", "CRPIX4", "CRVAL4", "CDELT4", "CUNIT4"):
            header.remove(key, ignore_missing=True)
        header["NAXIS"] = 3
    else:
        data = cube[None]
    known = [b for b in beams if b is not None]
    hdus = []
    kind = None
    for key in ("BMAJ", "BMIN", "BPA", "CASAMBM"):
        header.remove(key, ignore_missing=True)
    beamless = [b is None and not e for b, e in zip(beams, empty_plane)]
    if known and any(beamless):
        raise CubeError("some channel files have a restoring beam and some do not")
    beams = [(0.0, 0.0, 0.0) if b is None else b for b in beams]
    if known and len(set(known)) == 1:
        kind = "common"
        header["BMAJ"], header["BMIN"], header["BPA"] = known[0]
    elif known:
        kind = "per-plane"
        header["CASAMBM"] = (True, "per-plane beams in the BEAMS table")
        b = np.asarray(beams)
        table = fits.BinTableHDU.from_columns(
            [
                fits.Column("BMAJ", "1E", unit="arcsec", array=b[:, 0] * 3600),
                fits.Column("BMIN", "1E", unit="arcsec", array=b[:, 1] * 3600),
                fits.Column("BPA", "1E", unit="deg", array=b[:, 2]),
                fits.Column("CHAN", "1J", array=np.arange(nchan, dtype=np.int32)),
                fits.Column("POL", "1J", array=np.zeros(nchan, np.int32)),
            ],
            name="BEAMS",
        )
        table.header["NCHAN"] = nchan
        table.header["NPOL"] = 1
        hdus.append(table)
    primary = fits.PrimaryHDU(data=data, header=header)
    fits.HDUList([primary, *hdus]).writeto(out, overwrite=overwrite)
    return {"planes": nchan, "blanked": blanked, "beams": kind, "specsys": specsys}
