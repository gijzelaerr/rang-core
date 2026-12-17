# SPDX-License-Identifier: MIT
"""Issue #587: `rang.qa.read_image` honours `CUNIT`/`CRPIX`/`CDELT` on `FREQ`
axes (`#559`), `Image.beam_deg` and `find_sources` reject missing or
non-positive `BMAJ`/`BMIN`, `read_catalogue` respects `deg` units on
sexagesimal RA strings, and `rang.report.flag_breakdown` handles multi-SPW
`SPECTRAL_WINDOW` tables with differing channel counts."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits
from rang import core_ms_write, qa, report

ROOT = Path(__file__).resolve().parents[1]
_qa_spec = importlib.util.spec_from_file_location(
    "qa394_for_587", ROOT / "tests" / "test_qa_394.py"
)
qa394 = importlib.util.module_from_spec(_qa_spec)
_qa_spec.loader.exec_module(qa394)

_w1_spec = importlib.util.spec_from_file_location(
    "w1_for_587", ROOT / "examples" / "w1_writeback.py"
)
w1 = importlib.util.module_from_spec(_w1_spec)
_w1_spec.loader.exec_module(w1)


def test_qa_read_image_honours_cunit_and_crpix_on_freq_axis(tmp_path):
    base = qa394.make_image(tmp_path / "base-image.fits")
    with fits.open(base) as hdul:
        hdr, dat = hdul[0].header.copy(), hdul[0].data.copy()

    # 1.284 GHz with CUNIT3='GHz'
    hdr_ghz = hdr.copy()
    hdr_ghz["CRVAL3"] = 1.284
    hdr_ghz["CDELT3"] = 0.001
    hdr_ghz["CUNIT3"] = "GHz"
    p_ghz = tmp_path / "ghz-image.fits"
    fits.writeto(p_ghz, dat, hdr_ghz)
    img_ghz = qa.read_image(p_ghz)
    assert img_ghz.freq_hz == pytest.approx(1.284e9)

    # Pixel 1 offset when CRPIX3 != 1 in MHz
    hdr_mhz = hdr.copy()
    hdr_mhz["CRVAL3"] = 1200.0
    hdr_mhz["CRPIX3"] = 3.0
    hdr_mhz["CDELT3"] = -10.0
    hdr_mhz["CUNIT3"] = "MHz"
    p_mhz = tmp_path / "mhz-image.fits"
    fits.writeto(p_mhz, dat, hdr_mhz)
    img_mhz = qa.read_image(p_mhz)
    assert img_mhz.freq_hz == pytest.approx(1220.0e6)

    # Non-frequency CUNIT3 refused
    hdr_bad = hdr.copy()
    hdr_bad["CUNIT3"] = "arcsec"
    p_bad = tmp_path / "bad-image.fits"
    fits.writeto(p_bad, dat, hdr_bad)
    with pytest.raises(ValueError, match="CUNIT3"):
        qa.read_image(p_bad)


@pytest.mark.parametrize("bmin", [None, 0.0, -1e-3, float("nan")])
def test_qa_find_sources_refuses_missing_or_nonpositive_bmin(tmp_path, bmin):
    base = qa394.make_image(tmp_path / "beam-image.fits")
    img = qa.read_image(base)
    hdr = dict(img.header)
    if bmin is None:
        del hdr["BMIN"]
    else:
        hdr["BMIN"] = bmin
    mod = qa.Image(img.data, img.wcs, hdr, img.freq_hz, img.path)
    if bmin is None:
        assert mod.beam_deg is None
    rms = qa.robust_rms(mod.data)
    with pytest.raises(ValueError, match="BMAJ|BMIN|beam"):
        qa.find_sources(mod, rms)


def test_qa_read_catalogue_honours_deg_unit_on_sexagesimal_ra(tmp_path):
    tsv = tmp_path / "vizier_deg.tsv"
    tsv.write_text(
        "# VizieR export with sexagesimal degrees\n"
        "RAJ2000\tDEJ2000\tS1.4\n"
        "deg\tdeg\tmJy\n"
        "----------\t----------\t------\n"
        "150 00 36.0\t-29 59 24.0\t500.0\n",
        encoding="utf-8",
    )
    cat = qa.read_catalogue(tsv, "nvss")
    assert len(cat) == 1
    assert cat.ra[0] == pytest.approx(150.01, abs=1e-5)
    assert cat.dec[0] == pytest.approx(-29.99, abs=1e-5)


@pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
def test_report_flag_breakdown_handles_variable_spw_channel_counts(tmp_path):
    ms = w1.make_ms(tmp_path / "multispw.ms", 6, 8, ncorr=4, flag="tiled", nant=3)
    with core_ms_write.open_table(ms / "ANTENNA", readonly=False) as ta:
        ta.addrows(3)
        ta.putcol("NAME", ["m000", "m001", "m002"])
    with core_ms_write.open_table(ms / "FIELD", readonly=False) as tf:
        tf.addrows(1)
        tf.putcol("NAME", ["TARGET"])
        tf.putcol("PHASE_DIR", np.zeros((1, 1, 2), np.float64))
    with core_ms_write.open_table(ms / "SPECTRAL_WINDOW", readonly=False) as tsw:
        # Add a second SPW with 4 channels instead of 8 so whole-column getcol fails
        tsw.addrows(1)
        tsw.putcell("CHAN_FREQ", 1, np.linspace(2.0e9, 2.3e9, 4))
        tsw.putcell("CHAN_WIDTH", 1, np.full(4, 1e8))
        tsw.putcell("EFFECTIVE_BW", 1, np.full(4, 1e8))
        tsw.putcell("RESOLUTION", 1, np.full(4, 1e8))
        tsw.putcol("NUM_CHAN", np.array([8, 4], np.int32))
    with core_ms_write.open_table(ms, readonly=False) as tm:
        tm.putcol("ANTENNA1", np.array([0, 0, 1, 0, 0, 1], np.int32))
        tm.putcol("ANTENNA2", np.array([1, 2, 2, 1, 2, 2], np.int32))

    rec = report.flag_breakdown(ms)
    assert len(rec["channels"]["freq_mhz"]) == 8
    assert rec["cells"] == 6 * 8 * 4
