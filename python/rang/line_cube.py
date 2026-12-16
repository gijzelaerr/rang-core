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

import io
import os
import re
from pathlib import Path

import numpy as np

FITS_BLOCK = 2880
_RAW_FLOAT_DTYPES = {-32: ">f4", -64: ">f8"}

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


def _can_stream_raw(header):
    return (
        int(header.get("BITPIX", 0)) in _RAW_FLOAT_DTYPES
        and header.get("BSCALE", 1) == 1
        and header.get("BZERO", 0) == 0
    )


def _assemble_fallback(
    files,
    out,
    first,
    freqs,
    beams,
    width,
    specsys,
    restfreq_hz,
    velocity,
    drop_stokes,
    blank_empty,
    overwrite,
):
    from astropy.io import fits

    planes = []
    for path in files:
        with fits.open(path, memmap=False) as hdul:
            planes.append(np.array(hdul[0].data[0, 0]))
    cube = np.stack(planes)
    empty_plane = [not np.any(np.nan_to_num(p, nan=0.0) != 0) for p in planes]
    blanked = []
    if blank_empty:
        blanked = [i for i, e in enumerate(empty_plane) if e]
        for i in blanked:
            cube[i] = np.nan
    header, kind, hdus, specsys = _build_cube_hdus(
        first,
        len(planes),
        freqs,
        width,
        beams,
        empty_plane,
        specsys,
        restfreq_hz,
        velocity,
        drop_stokes,
    )
    data = cube if drop_stokes else cube[None]
    primary = fits.PrimaryHDU(data=data, header=header)
    fits.HDUList([primary, *hdus]).writeto(out, overwrite=overwrite)
    return {
        "planes": len(planes),
        "blanked": blanked,
        "beams": kind,
        "specsys": specsys,
    }


def _build_cube_hdus(
    first,
    nchan,
    freqs,
    width,
    beams,
    empty_plane,
    specsys,
    restfreq_hz,
    velocity,
    drop_stokes,
):
    from astropy.io import fits

    header = first.copy()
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
        for key in ("NAXIS4", "CTYPE4", "CRPIX4", "CRVAL4", "CDELT4", "CUNIT4"):
            header.remove(key, ignore_missing=True)
        header["NAXIS"] = 3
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
    return header, kind, hdus, specsys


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
    """Stack the per-channel FITS `files` (channel order) into `out`,
    streaming one plane at a time so peak memory scales with a single plane.
    Returns {"planes", "blanked", "beams": "common" | "per-plane" | None,
    "specsys"}."""
    from astropy.io import fits

    files = [Path(f) for f in files]
    if not files:
        raise CubeError("no channel files")
    out = Path(out)
    if out.exists() and not overwrite:
        raise CubeError(f"{out} exists; remove it or pass overwrite")
    freqs, beams, offsets, empty_plane = [], [], [], []
    first = None
    stream_ok = True
    bitpix = None
    plane_bytes = 0
    for path in files:
        with open(path, "rb") as fh:
            h = fits.Header.fromfile(fh)
            offset = fh.tell()
            if h.get("NAXIS") != 4 or h.get("CTYPE3") != "FREQ" or h.get("NAXIS3") != 1:
                raise CubeError(f"{path}: not a one-channel image (NAXIS 4, FREQ)")
            if h.get("NAXIS4") != 1:
                raise CubeError(f"{path}: one Stokes plane expected")
            if first is None:
                first = h.copy()
                bitpix = int(h["BITPIX"])
                stream_ok = _can_stream_raw(h)
                npix = int(h["NAXIS1"]) * int(h["NAXIS2"])
                plane_bytes = npix * (abs(bitpix) // 8)
            else:
                if (h["NAXIS1"], h["NAXIS2"]) != (first["NAXIS1"], first["NAXIS2"]):
                    raise CubeError(f"{path}: image size differs from {files[0]}")
                if int(h["BITPIX"]) != bitpix or not _can_stream_raw(h):
                    stream_ok = False
            for key in ("CRVAL1", "CRVAL2", "CDELT1", "CDELT2", "CTYPE1", "CTYPE2"):
                if h.get(key) != first.get(key):
                    raise CubeError(f"{path}: {key} differs from {files[0]}")
            freqs.append(float(h["CRVAL3"]))
            beams.append(_beam(h))
            offsets.append(offset)
            if stream_ok:
                raw = fh.read(plane_bytes)
                if len(raw) != plane_bytes:
                    raise CubeError(f"{path}: truncated FITS data payload")
                arr = np.frombuffer(raw, dtype=_RAW_FLOAT_DTYPES[bitpix])
                empty_plane.append(not bool(np.any(np.nan_to_num(arr, nan=0.0) != 0)))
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
    if not stream_ok:
        return _assemble_fallback(
            files,
            out,
            first,
            freqs,
            beams,
            width,
            specsys,
            restfreq_hz,
            velocity,
            drop_stokes,
            blank_empty,
            overwrite,
        )
    nchan = len(files)
    nx, ny = int(first["NAXIS1"]), int(first["NAXIS2"])
    blanked = [i for i, e in enumerate(empty_plane) if e] if blank_empty else []
    header, kind, hdus, specsys = _build_cube_hdus(
        first,
        nchan,
        freqs,
        width,
        beams,
        empty_plane,
        specsys,
        restfreq_hz,
        velocity,
        drop_stokes,
    )
    # Format the primary header and any trailing BEAMS extension via a 1-voxel
    # HDUList so card placement, EXTEND and table bytes match Astropy verbatim.
    dummy_shape = (1, 1, 1) if drop_stokes else (1, 1, 1, 1)
    dummy_dtype = np.float32 if bitpix == -32 else np.float64
    template_buf = io.BytesIO()
    fits.HDUList(
        [
            fits.PrimaryHDU(
                data=np.zeros(dummy_shape, dtype=dummy_dtype), header=header
            ),
            *hdus,
        ]
    ).writeto(template_buf)
    template_bytes = template_buf.getvalue()
    with io.BytesIO(template_bytes) as tfh:
        prim_hdr = fits.Header.fromfile(tfh)
        dummy_end = tfh.tell() + FITS_BLOCK  # 1 voxel pads to one 2880-byte block
    prim_hdr["NAXIS1"] = nx
    prim_hdr["NAXIS2"] = ny
    prim_hdr["NAXIS3"] = nchan
    prim_hdr_bytes = prim_hdr.tostring(sep="", endcard=True, padding=True).encode(
        "ascii"
    )
    tail_bytes = template_bytes[dummy_end:]
    nan_plane = None
    if blanked:
        nan_arr = np.empty(nx * ny, dtype=_RAW_FLOAT_DTYPES[bitpix])
        nan_arr[:] = np.nan
        nan_plane = nan_arr.tobytes()
    total_data_bytes = nchan * plane_bytes
    pad_bytes = b"\x00" * ((-total_data_bytes) % FITS_BLOCK)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.name}.{os.getpid()}.tmp")
    try:
        with open(tmp, "wb") as out_fh:
            out_fh.write(prim_hdr_bytes)
            for i, (path, offset) in enumerate(zip(files, offsets)):
                if blank_empty and empty_plane[i]:
                    out_fh.write(nan_plane)
                else:
                    with open(path, "rb") as in_fh:
                        in_fh.seek(offset)
                        raw = in_fh.read(plane_bytes)
                        if len(raw) != plane_bytes:
                            raise CubeError(f"{path}: truncated FITS data payload")
                        out_fh.write(raw)
            if pad_bytes:
                out_fh.write(pad_bytes)
            if tail_bytes:
                out_fh.write(tail_bytes)
        os.replace(tmp, out)
    except BaseException:
        if tmp.exists():
            tmp.unlink()
        raise
    return {"planes": nchan, "blanked": blanked, "beams": kind, "specsys": specsys}
