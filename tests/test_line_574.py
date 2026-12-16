# SPDX-License-Identifier: MIT
"""Issue #574: descending-frequency Measurement Sets (such as velocity-grid
`line regrid` output with positive velocity step) align empty-channel `CRVAL3`
offsets and descending-frequency 3-D mask cubes with `gemclean`'s ascending
frequency output order (`core/src/gemclean/spectral.rs:28-30`).
"""

import importlib.util
from pathlib import Path

import numpy as np
import pytest
from rang import core_ms, core_ms_write, line_cube, line_image

fits = pytest.importorskip("astropy.io.fits")
pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("g8", ROOT / "tests/test_g8_gemclean.py")
g8 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g8)

OPTS = [
    "-size", "64", "64", "-scale", "8asec", "-weight", "briggs", "0",
    "-niter", "30", "-gain", "0.1", "-mgain", "0.8", "-auto-threshold", "0.5",
    "-data-column", "DATA", "-no-update-model-required", "-j", "1",
]  # fmt: skip


def _descending_ms(path: Path) -> Path:
    ms = g8.tiny_ms(path)
    with core_ms_write.open_table(ms / "SPECTRAL_WINDOW", readonly=False) as sw:
        freq = np.asarray(sw.getcol("CHAN_FREQ")[0], float)[::-1].copy()
        width = -np.abs(np.asarray(sw.getcol("CHAN_WIDTH")[0], float))
        sw.putcol("CHAN_FREQ", freq[None])
        sw.putcol("CHAN_WIDTH", width[None])
    return ms


def test_descending_chan_freq_empty_channel_and_mask_order(tmp_path):
    ms = _descending_ms(tmp_path / "desc.ms")
    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as sw:
        ms_freq = np.asarray(sw.getcol("CHAN_FREQ")[0], float)
    assert ms_freq[1] < ms_freq[0]
    asc_freq = np.sort(ms_freq)

    # Flag MS channel 6 (which is ascending channel 1 of 0..7) completely.
    with core_ms_write.open_table(ms, readonly=False) as t:
        flag = t.getcol("FLAG")
        flag[:, 6] = True
        t.putcol("FLAG", flag)

    out = line_image.run(ms, tmp_path / "c", OPTS, channels=(0, 4), batch=4)
    assert out["empty"] == [1]
    files = line_cube.channel_files(tmp_path / "c", "image")
    assembled = line_cube.assemble(files, tmp_path / "cube.fits")
    assert assembled["blanked"] == [1]
    assert fits.getheader(tmp_path / "c-0001-image.fits")["CRVAL3"] == pytest.approx(
        asc_freq[1]
    )

    # Unflag and verify a descending-FREQ 3-D mask cube (CDELT3 < 0) maps planes
    # to their true frequencies rather than reversed.
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("FLAG", np.zeros_like(flag))
    h = fits.Header()
    df = float(ms_freq[1] - ms_freq[0])  # negative
    h["CTYPE3"], h["CRVAL3"], h["CDELT3"], h["CRPIX3"] = (
        "FREQ",
        float(ms_freq[0]),
        df,
        1.0,
    )
    mask = np.zeros((2, 64, 64), dtype=np.float32)
    mask[0, 28:36, 28:36] = 1.0  # highest frequency (asc channel 7, k=1)
    mask[1, 0:4, 0:4] = 1.0  # lowest frequency (asc channel 6, k=0)
    fits.PrimaryHDU(mask, h).writeto(tmp_path / "desc_mask.fits")

    line_image.run(
        ms, tmp_path / "m", OPTS, channels=(6, 8), mask=tmp_path / "desc_mask.fits"
    )
    m_low = np.squeeze(fits.getdata(tmp_path / "m-0000-model.fits"))
    m_high = np.squeeze(fits.getdata(tmp_path / "m-0001-model.fits"))
    assert np.count_nonzero(m_low[4:, 4:]) == 0
    assert np.count_nonzero(m_high[28:36, 28:36]) > 0
