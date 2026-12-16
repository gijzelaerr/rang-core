# SPDX-License-Identifier: MIT
"""Issue #570: an all-zero `-fits-mask` (or a 3-D line mask cube with line-free
all-zero channel planes) cleans zero components and leaves dirty = residual =
restored and model = 0, matching WSClean 3.7 / Radler (`radler.cc` `ReadMask`,
`algorithms/generic_clean.cc:70`).
"""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest
from rang import core_ms_write, line_image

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
    "-niter", "50", "-gain", "0.1", "-mgain", "0.8", "-auto-threshold", "0.5",
    "-data-column", "DATA", "-no-update-model-required", "-j", "1",
]  # fmt: skip


def test_all_zero_mask_plane_cleans_zero_components_without_failing(tmp_path):
    ms = g8.tiny_ms(tmp_path / "x.ms")
    h = fits.Header()
    h["CTYPE3"], h["CRVAL3"], h["CDELT3"], h["CRPIX3"] = "FREQ", 1.28e9, 2e5, 1.0
    mask = np.zeros((3, 64, 64), dtype=np.float32)
    # Plane 0 and plane 2 are line-free (all zeros); plane 1 masks the centre source.
    mask[1, 28:36, 28:36] = 1.0
    mask_path = tmp_path / "mask.fits"
    fits.PrimaryHDU(mask, h).writeto(mask_path)

    out = line_image.run(
        ms, tmp_path / "cube" / "c", OPTS, channels=(0, 3), batch=4, mask=mask_path
    )
    assert out["planes"] == 3

    # Line-free planes (0 and 2): zero model, residual == dirty == image.
    for k in (0, 2):
        dirty = fits.getdata(tmp_path / "cube" / f"c-{k:04d}-dirty.fits")
        model = fits.getdata(tmp_path / "cube" / f"c-{k:04d}-model.fits")
        resid = fits.getdata(tmp_path / "cube" / f"c-{k:04d}-residual.fits")
        image = fits.getdata(tmp_path / "cube" / f"c-{k:04d}-image.fits")
        assert not np.any(model != 0.0)
        assert resid.tobytes() == dirty.tobytes()
        assert image.tobytes() == dirty.tobytes()

    # Plane 1 cleaned inside its mask.
    model1 = fits.getdata(tmp_path / "cube" / "c-0001-model.fits")
    assert np.any(model1 != 0.0)

    # Also test direct gemclean with -threshold 0 (no -auto-threshold) on an all-zero mask.
    zero_plane = tmp_path / "zero_plane.fits"
    line_image._write_plane(h, mask[0], zero_plane)
    line_image._gemclean(
        [
            "-name",
            tmp_path / "z",
            "-size",
            "64",
            "64",
            "-scale",
            "8asec",
            "-niter",
            "50",
            "-nmiter",
            "5",
            "-fits-mask",
            zero_plane,
            "-data-column",
            "DATA",
            "-no-update-model-required",
            "-j",
            "1",
            ms,
        ],
        lambda _: None,
    )
    mask_report = json.loads((tmp_path / "z-mask.json").read_text(encoding="utf-8"))
    assert mask_report["fits_mask_pixels"] == 0
    assert mask_report["picks"] == 0
    assert fits.getheader(tmp_path / "z-image.fits")["WSCNITER"] == 0
    assert not np.any(fits.getdata(tmp_path / "z-model.fits") != 0.0)
    assert (
        fits.getdata(tmp_path / "z-residual.fits").tobytes()
        == fits.getdata(tmp_path / "z-dirty.fits").tobytes()
    )
