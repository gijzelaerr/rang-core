# SPDX-License-Identifier: MIT
"""Issue #577: 1-channel / all-NaN / all-zero cube edge cases:
1. `line_imcontsub.knot_layout` refuses `nchan < 2` with `ImContSubError`
   instead of raising `IndexError`.
2. `line_cube.assemble` treats an all-`NaN` plane without a restoring beam as
   empty in both `blank_empty` and the beam check.
3. `line_stage._cube_loop` stops cleanly without `ZeroDivisionError` when the
   cube RMS is `0.0` or `NaN`.
"""

from pathlib import Path

import numpy as np
import pytest
from snel import line_cube, line_imcontsub, line_stage

fits = pytest.importorskip("astropy.io.fits")


def test_knot_layout_refuses_single_channel_with_imcontsub_error():
    with pytest.raises(line_imcontsub.ImContSubError, match="at least 2 channels"):
        line_imcontsub.knot_layout([1.42e9], 1000.0)


def test_assemble_treats_all_nan_plane_as_empty_consistently(tmp_path):
    for c in range(2):
        data = np.full((1, 1, 8, 8), np.nan if c == 0 else 1.0, dtype=np.float32)
        h = fits.Header()
        h["CTYPE1"], h["CRVAL1"], h["CDELT1"], h["CRPIX1"] = (
            "RA---SIN",
            10.0,
            -1e-3,
            5.0,
        )
        h["CTYPE2"], h["CRVAL2"], h["CDELT2"], h["CRPIX2"] = (
            "DEC--SIN",
            -30.0,
            1e-3,
            5.0,
        )
        h["CTYPE3"], h["CRVAL3"], h["CDELT3"], h["CRPIX3"] = (
            "FREQ",
            1.4e9 + c * 1e5,
            1e5,
            1.0,
        )
        h["CTYPE4"], h["CRVAL4"], h["CDELT4"], h["CRPIX4"] = "STOKES", 1.0, 1.0, 1.0
        if c == 1:
            h["BMAJ"], h["BMIN"], h["BPA"] = 1e-2, 1e-2, 0.0
        fits.PrimaryHDU(data, h).writeto(tmp_path / f"p-{c:04d}-image.fits")

    res = line_cube.assemble(
        line_cube.channel_files(tmp_path / "p"), tmp_path / "out.fits"
    )
    assert res["blanked"] == [0]


def test_cube_loop_handles_zero_rms_without_zero_division(tmp_path, monkeypatch):
    def fake_run(ms, name, extra, channels=None, batch=16, mask=None, log=None):
        Path(name).parent.mkdir(parents=True, exist_ok=True)
        for c in range(2):
            data = np.zeros((1, 1, 8, 8), dtype=np.float32)
            h = fits.Header()
            h["CTYPE1"], h["CRVAL1"], h["CDELT1"], h["CRPIX1"] = (
                "RA---SIN",
                10.0,
                -1e-3,
                5.0,
            )
            h["CTYPE2"], h["CRVAL2"], h["CDELT2"], h["CRPIX2"] = (
                "DEC--SIN",
                -30.0,
                1e-3,
                5.0,
            )
            h["CTYPE3"], h["CRVAL3"], h["CDELT3"], h["CRPIX3"] = (
                "FREQ",
                1.4e9 + c * 1e5,
                1e5,
                1.0,
            )
            h["CTYPE4"], h["CRVAL4"], h["CDELT4"], h["CRPIX4"] = (
                "STOKES",
                1.0,
                1.0,
                1.0,
            )
            fits.PrimaryHDU(data, h).writeto(f"{name}-{c:04d}-image.fits")
        return {"planes": 2, "batches": 1, "empty": [], "files": []}

    class FakeImage:
        @staticmethod
        def ms_channels(ms):
            return 2

        run = staticmethod(fake_run)

    class FakeMask:
        @staticmethod
        def make(cube_in, mask_out, **kwargs):
            with fits.open(cube_in, memmap=False) as h:
                fits.PrimaryHDU(
                    np.zeros_like(h[0].data, dtype=np.uint8), h[0].header
                ).writeto(mask_out, overwrite=True)

    monkeypatch.setattr(line_cube, "specsys_of_ms", lambda ms: "TOPOCENT")
    from snel import core_config

    cfg = core_config.resolve(
        {
            "version": 1,
            "line": {
                "cube": {
                    "nchans": 2,
                    "mask_iterations": 3,
                    "mask_converge": 1.1,
                    "velocity": False,
                    "extra_args": ["-data-column", "DATA"],
                }
            },
        }
    )[0]["line"]
    monkeypatch.setattr(line_stage, "cube_rms", lambda path, mask=None: 0.0)
    record = line_stage._cube_loop(
        tmp_path / "dummy.ms",
        0,
        cfg,
        1.42e9,
        tmp_path / "out",
        lambda _: None,
        line_cube,
        FakeImage,
        FakeMask,
    )
    assert len(record["runs"]) == 2
