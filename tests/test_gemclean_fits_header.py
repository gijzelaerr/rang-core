# SPDX-License-Identifier: MIT
"""GeMClean's FITS headers carry the observation keys WSClean 3.7 writes
(TELESCOP, OBSERVER, OBJECT, DATE-OBS and the WSC* settings), plus MJD-OBS
and RADESYS, and astropy reads them: the time as an astropy Time, the frame
through astropy.wcs. WSClean's HISTORY (the command line) and WSCDATAC
(the column read) are left out, so the same image keeps the same bytes."""

import importlib.util
import warnings
from pathlib import Path

import numpy as np
from rang import core_ms_write

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("g8", HERE / "test_g8_gemclean.py")
g8 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g8)

# 2019-03-21T07:38:42.25 UTC as a casacore time (MJD seconds).
START = (58563.0 + (7 * 3600 + 38 * 60 + 42.25) / 86400.0) * 86400.0


def _observed_ms(path):
    ms = g8.tiny_ms(path)
    with core_ms_write.open_table(ms / "OBSERVATION", readonly=False) as t:
        if t.nrows() == 0:
            t.addrows(1)
        t.putcol("TELESCOPE_NAME", ["MeerKAT"])
        t.putcol("OBSERVER", ["Some Observer"])
    with core_ms_write.open_table(ms, readonly=False) as t:
        times = START + 8.0 * (np.arange(g8.NROW) // 28)
        t.putcol("TIME", times)
    return ms


def _check(header):
    from astropy.time import Time
    from astropy.wcs import WCS

    assert header["TELESCOP"] == "MeerKAT"
    assert header["OBSERVER"] == "Some Observer"
    assert header["OBJECT"] == "CAL"
    assert header["DATE-OBS"] == "2019-03-21T07:38:42.2" or header["DATE-OBS"] == (
        "2019-03-21T07:38:42.3"
    )
    t = Time(header["DATE-OBS"], format="isot", scale="utc")
    assert abs((t.mjd - header["MJD-OBS"]) * 86400.0) < 0.06
    assert abs(header["MJD-OBS"] * 86400.0 - START) < 1e-3
    assert header["RADESYS"] in ("FK5", "ICRS")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        w = WCS(header)
    assert w.wcs.radesys == header["RADESYS"]
    assert "WSCDATAC" not in header
    assert header["WSCFIELD"] == 0
    assert header["WSCWEIGH"] == "Briggs'(0)"
    assert header["WSCGAIN"] == 0.1 and header["WSCMGAIN"] == 0.8
    assert "HISTORY" not in header


def test_single_image_header_keys(tmp_path):
    from astropy.io import fits

    ms = _observed_ms(tmp_path / "x.ms")
    out = g8.run([g8.script(), "-name", tmp_path / "g", *g8.SMALL, "-j", "2", ms])
    assert out.returncode == 0, out.stdout + out.stderr
    for kind in g8.FILES:
        _check(fits.getheader(tmp_path / f"g-{kind}.fits"))
    assert fits.getheader(tmp_path / "g-model.fits")["BUNIT"] == "JY/PIXEL"


def test_channel_and_mfs_header_keys(tmp_path):
    from astropy.io import fits

    ms = _observed_ms(tmp_path / "x.ms")
    argv = [*g8.SMALL, "-channels-out", "2", "-join-channels", "-j", "2", ms]
    out = g8.run([g8.script(), "-name", tmp_path / "c", *argv])
    assert out.returncode == 0, out.stdout + out.stderr
    for name in ("c-0000-image", "c-0001-residual", "c-MFS-image", "c-MFS-psf"):
        _check(fits.getheader(tmp_path / f"{name}.fits"))


def test_polarisation_header_keys(tmp_path):
    from astropy.io import fits

    ms = _observed_ms(tmp_path / "x.ms")
    argv = [*g8.SMALL, "-pol", "IQ", "-j", "2", ms]
    out = g8.run([g8.script(), "-name", tmp_path / "p", *argv])
    assert out.returncode == 0, out.stdout + out.stderr
    for name in ("p-I-image", "p-Q-residual"):
        _check(fits.getheader(tmp_path / f"{name}.fits"))
