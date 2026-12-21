# SPDX-License-Identifier: MIT
"""Issue #582: `mosaic.pb_images` overwrites existing outputs and records the
parsed frequency in MHz (issue #559: CUNITn, CRPIXn, RESTFRQ), and `alpha_pb`
refuses images without a FREQ axis with `MosaicError`."""

import numpy as np
import pytest

pytest.importorskip("scipy")
import test_gc_mosaic as gcm
from astropy.coordinates import SkyCoord
from astropy.io import fits
from snel import mosaic

CENTRE = SkyCoord(266.25, -28.94, unit="deg")


def _write_edited(path, edit):
    gcm.write_pointing(path, CENTRE)
    with fits.open(path) as hdul:
        header, data = hdul[0].header.copy(), hdul[0].data.copy()
    edit(header)
    fits.writeto(path, data, header, overwrite=True)


def test_pb_images_overwrites_existing_outputs_and_records_parsed_mhz(tmp_path):
    prefix = tmp_path / "img"

    def to_ghz(h):
        h["CUNIT3"] = "GHz"
        h["CRVAL3"] = gcm.FREQ_MHZ * 1e-3
        h["CDELT3"] = 0.856

    _write_edited(tmp_path / "img-image.fits", to_ghz)
    first = mosaic.pb_images(prefix, beam_name="mauch")
    assert first["img-pb.fits"] == f"mauch at {gcm.FREQ_MHZ:.3f} MHz"
    assert first["img-image-pb.fits"] == f"mauch at {gcm.FREQ_MHZ:.3f} MHz"
    with fits.open(tmp_path / "img-pb.fits") as hdul:
        assert f"{gcm.FREQ_MHZ:.3f} MHz" in "\n".join(hdul[0].header.get("HISTORY", []))
    with fits.open(tmp_path / "img-image-pb.fits") as hdul:
        assert f"{gcm.FREQ_MHZ:.3f} MHz" in "\n".join(hdul[0].header.get("HISTORY", []))

    # Rerunning on the same prefix must overwrite cleanly.
    second = mosaic.pb_images(prefix, beam_name="mauch")
    assert second == first


def test_pb_images_records_restfrq_when_no_freq_axis(tmp_path):
    prefix = tmp_path / "rest"
    path = tmp_path / "rest-image.fits"
    gcm.write_pointing(path, CENTRE)
    with fits.open(path) as hdul:
        plane = hdul[0].data[0, 0].astype(np.float32)
        cel = mosaic.WCS(hdul[0].header).celestial.to_header()
    cel["RESTFRQ"] = 1420.405e6
    fits.writeto(path, plane, cel, overwrite=True)

    got = mosaic.pb_images(prefix, beam_name="mauch")
    assert got["rest-pb.fits"] == "mauch at 1420.405 MHz"


@pytest.mark.parametrize("missing_tag", ["0001", "MFS"])
def test_alpha_pb_refuses_missing_frequency_with_mosaic_error(tmp_path, missing_tag):
    prefix = tmp_path / "sp"
    for tag in ("0000", "0001", "MFS"):
        img = tmp_path / f"sp-{tag}-image.fits"
        gcm.write_pointing(img, CENTRE)
        with fits.open(img) as hdul:
            plane = hdul[0].data[0, 0].astype(np.float32)
            cel = mosaic.WCS(hdul[0].header).celestial.to_header()
        if tag != missing_tag:
            cel["RESTFRQ"] = (1000.0 if tag == "0000" else 1200.0) * 1e6
        fits.writeto(img, plane, cel, overwrite=True)
        fits.writeto(
            tmp_path / f"sp-{tag}-residual.fits",
            np.full_like(plane, 1e-5),
            cel,
            overwrite=True,
        )
        if tag != "MFS":
            fits.writeto(
                tmp_path / f"sp-{tag}-pb.fits",
                np.ones_like(plane),
                cel,
                overwrite=True,
            )

    with pytest.raises(mosaic.MosaicError, match="no FREQ axis"):
        mosaic.alpha_pb(prefix)
