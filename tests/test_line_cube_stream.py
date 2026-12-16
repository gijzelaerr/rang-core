# SPDX-License-Identifier: MIT
"""Byte-identical verification for `line-cube-stream` (S1): plane-by-plane
streaming in `line_cube.assemble`, `line_stage.cube_rms`, and
`line_qa.channel_qa`.
"""

from pathlib import Path

import numpy as np
import pytest
from rang import line_cube, line_qa, line_stage

fits = pytest.importorskip("astropy.io.fits")


def _reference_assemble(
    files,
    out,
    specsys=None,
    restfreq_hz=line_cube.HI_REST_HZ,
    velocity=False,
    drop_stokes=False,
    blank_empty=True,
    overwrite=False,
):
    files = [Path(f) for f in files]
    planes, freqs, beams = [], [], []
    first = None
    for path in files:
        with fits.open(path, memmap=False) as hdul:
            h, data = hdul[0].header, hdul[0].data
            if first is None:
                first = h.copy()
            planes.append(np.array(data[0, 0]))
            freqs.append(float(h["CRVAL3"]))
            beams.append(line_cube._beam(h))
    freqs = np.asarray(freqs)
    if len(freqs) > 1:
        width = float((freqs[-1] - freqs[0]) / (len(freqs) - 1))
    else:
        width = float(first.get("CDELT3", 1.0))
    cube = np.stack(planes)
    blanked = []
    empty_plane = [not np.any(np.nan_to_num(p, nan=0.0) != 0) for p in planes]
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
        header["CRVAL3"] = line_cube.C_LIGHT * (1 - freqs[0] / restfreq_hz)
        header["CDELT3"] = -line_cube.C_LIGHT * width / restfreq_hz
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


def _reference_cube_rms(path, mask=None):
    with fits.open(path, memmap=False) as h:
        data = np.asarray(h[0].data, np.float64)
    keep = np.isfinite(data)
    if mask is not None:
        with fits.open(mask, memmap=False) as h:
            m = np.asarray(h[0].data).reshape(data.shape)
        keep &= m == 0
    if not keep.any():
        return float("nan")
    return float(np.sqrt(np.mean(data[keep] ** 2)))


@pytest.mark.parametrize("dtype", [np.float32, np.float64])
@pytest.mark.parametrize("drop_stokes", [False, True])
@pytest.mark.parametrize("per_plane_beams", [False, True])
def test_streaming_assemble_cube_rms_and_qa_are_byte_identical(
    tmp_path, dtype, drop_stokes, per_plane_beams, monkeypatch
):
    rng = np.random.default_rng(570)
    nchan, ny, nx = 7, 19, 23
    f0, df = 1.419e9, 26123.046875
    files = []
    for c in range(nchan):
        arr = rng.standard_normal((1, 1, ny, nx)).astype(dtype)
        if c == 2:
            arr[:] = 0
        elif c == 5:
            arr[0, 0, 0, 0] = np.nan
        h = fits.Header()
        h["CTYPE1"], h["CRVAL1"], h["CDELT1"], h["CRPIX1"] = (
            "RA---SIN",
            150.1,
            -1e-3,
            12.0,
        )
        h["CTYPE2"], h["CRVAL2"], h["CDELT2"], h["CRPIX2"] = (
            "DEC--SIN",
            2.2,
            1e-3,
            10.0,
        )
        h["CTYPE3"], h["CRVAL3"], h["CDELT3"], h["CRPIX3"] = (
            "FREQ",
            f0 + c * df,
            df,
            1.0,
        )
        h["CTYPE4"], h["CRVAL4"], h["CDELT4"], h["CRPIX4"] = "STOKES", 1.0, 1.0, 1.0
        h["SPECSYS"] = "BARYCENT"
        if c != 2:
            bmaj = 10 / 3600 + (c * 1e-4 if per_plane_beams else 0.0)
            h["BMAJ"], h["BMIN"], h["BPA"] = bmaj, 8 / 3600, 30.0
        p = tmp_path / f"ch-{c:04d}-image.fits"
        fits.PrimaryHDU(arr, h).writeto(p)
        files.append(p)

    got_cube = tmp_path / "got.fits"
    want_cube = tmp_path / "want.fits"
    got_meta = line_cube.assemble(
        files, got_cube, specsys="BARYCENT", drop_stokes=drop_stokes
    )
    want_meta = _reference_assemble(
        files, want_cube, specsys="BARYCENT", drop_stokes=drop_stokes
    )
    assert got_meta == want_meta
    assert got_cube.read_bytes() == want_cube.read_bytes()

    # Force multi-leaf pairwise tree recursion (`_RMS_LEAF_ELEMS = 256 >= 128`)
    # and assert 0-ULP (`==`) float64 bit-identity!
    monkeypatch.setattr(line_stage, "_RMS_LEAF_ELEMS", 256)
    mask_path = tmp_path / "mask.fits"
    mask_shape = (nchan, ny, nx) if drop_stokes else (1, nchan, ny, nx)
    mask_arr = (rng.random(mask_shape) < 0.25).astype(np.uint8)
    fits.PrimaryHDU(mask_arr).writeto(mask_path)

    assert line_stage.cube_rms(got_cube) == _reference_cube_rms(want_cube)
    assert line_stage.cube_rms(got_cube, mask=mask_path) == _reference_cube_rms(
        want_cube, mask=mask_path
    )

    # Verify channel_qa matches cube_planes reference bit-for-bit.
    got_qa = line_qa.channel_qa(got_cube)
    planes, freq, _ = line_qa.cube_planes(want_cube)
    assert got_qa["freq_hz"] == freq.tolist()
    assert np.array_equal(
        got_qa["rms"], [line_qa.robust_rms(p) for p in planes], equal_nan=True
    )
    assert np.array_equal(
        got_qa["mean"],
        [
            float(np.nanmean(p)) if np.isfinite(p).any() else float("nan")
            for p in planes
        ],
        equal_nan=True,
    )
