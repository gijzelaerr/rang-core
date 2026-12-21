# SPDX-License-Identifier: MIT
"""Byte-identical speed and memory tests for `snel.mosaic` and `snel.msv4`."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import zarr
from astropy.coordinates import SkyCoord
from astropy.io import fits
from snel import mosaic, msv4

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "gcm_speed", ROOT / "tests" / "test_gc_mosaic.py"
)
gcm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gcm)


def test_beam_function_memoises_per_frequency_table_identically(monkeypatch):
    calls = []
    real_mauch = mosaic.beam_mauch

    def counting_mauch(r_deg, freq_mhz):
        calls.append(float(freq_mhz))
        return real_mauch(r_deg, freq_mhz)

    monkeypatch.setattr(mosaic, "beam_mauch", counting_mauch)
    beam = mosaic.beam_function("mauch")
    radii_a = np.linspace(0.0, 1.5, 64)
    radii_b = np.linspace(0.2, 2.8, 128)

    y1 = beam(radii_a, 1284.0)
    y2 = beam(radii_b, 1284.0)
    y3 = beam(radii_a, 1350.0)
    assert calls == [1284.0, 1350.0]
    assert np.array_equal(
        y1,
        np.interp(
            radii_a,
            np.linspace(0.0, 3.0, 3001),
            real_mauch(np.linspace(0.0, 3.0, 3001), 1284.0),
            right=0.0,
        ),
    )
    assert np.array_equal(
        y2,
        np.interp(
            radii_b,
            np.linspace(0.0, 3.0, 3001),
            real_mauch(np.linspace(0.0, 3.0, 3001), 1284.0),
            right=0.0,
        ),
    )
    assert y3.shape == radii_a.shape


def test_pb_images_reuses_separation_for_matching_wcs_only(tmp_path, monkeypatch):
    c0 = SkyCoord(266.25, -28.94, unit="deg")
    c1 = SkyCoord(266.40, -28.94, unit="deg")
    for ch, centre in ((0, c0), (1, c0), (2, c1)):
        p = tmp_path / f"sub-{ch:04d}-image.fits"
        gcm.write_pointing(p, centre)
        with fits.open(p) as hdul:
            hdr, dat = hdul[0].header.copy(), hdul[0].data.copy()
        hdr["CRVAL3"] = (1200.0 + 50.0 * ch) * 1e6
        fits.writeto(p, dat, hdr, overwrite=True)

    sep_calls = []
    real_sep = mosaic.separation_deg

    def counting_sep(wcs, centre, rows, cols):
        sep_calls.append((centre.ra.deg, centre.dec.deg))
        return real_sep(wcs, centre, rows, cols)

    monkeypatch.setattr(mosaic, "separation_deg", counting_sep)
    rec = mosaic.pb_images(tmp_path / "sub", beam_name="mauch")
    assert len(rec) == 6
    # Channels 0 and 1 share celestial WCS (1 call); channel 2 has distinct CRVAL1 (2nd call).
    assert len(sep_calls) == 2


@pytest.mark.parametrize("shape", [(17, 3, 2), (25, 16, 4), (5, 0, 4)])
def test_packed_flags_roundtrip_and_write_flags_byte_identical(tmp_path, shape):
    nrow, nchan, ncorr = shape
    rng = np.random.default_rng(5839)
    raw = rng.integers(0, 2, size=shape, dtype=np.uint8).view(bool)

    pf = msv4._PackedFlags(nrow, nchan, ncorr)
    pf.set_rows(np.arange(0, nrow, 2), raw[::2])
    pf.set_rows(np.arange(1, nrow, 2), raw[1::2])
    assert len(pf) == nrow
    assert np.array_equal(pf[:], raw)
    for i in range(nrow):
        assert np.array_equal(pf[i], raw[i])

    if nchan == 0:
        return

    ntime, nbl = 6, 4
    ti = np.repeat(np.arange(ntime, dtype=np.int64), nbl)
    bi = np.tile(np.arange(nbl, dtype=np.int64), ntime)
    # Unsorted subset of rows across chunk boundaries
    chosen = rng.choice(ntime * nbl, size=min(nrow, ntime * nbl), replace=False)
    flags_sub = raw[: len(chosen)]
    pf_sub = pf.subset(np.arange(len(chosen)))

    part_stub = SimpleNamespace(
        name="p0",
        variables={"flag": "FLAG"},
        time=np.arange(ntime, dtype=np.float64),
        nbaseline=nbl,
    )

    for sub_name in ("packed", "dense"):
        zarr.create_array(
            store=str(tmp_path / sub_name / "p0" / "FLAG"),
            shape=(ntime, nbl, nchan, ncorr),
            chunks=(2, nbl, nchan, ncorr),
            dtype=np.uint8,
            fill_value=0,
        )

    rec_packed = msv4._write_flags(
        zarr, tmp_path / "packed", part_stub, ti, bi, (chosen, pf_sub)
    )
    rec_dense = msv4._write_flags(
        zarr, tmp_path / "dense", part_stub, ti, bi, (chosen, flags_sub)
    )
    assert rec_packed == rec_dense
    a_packed = zarr.open_array(
        store=str(tmp_path / "packed" / "p0" / "FLAG"), mode="r"
    )[:]
    a_dense = zarr.open_array(store=str(tmp_path / "dense" / "p0" / "FLAG"), mode="r")[
        :
    ]
    assert np.array_equal(a_packed, a_dense)
