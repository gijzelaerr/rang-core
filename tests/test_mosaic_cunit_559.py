# SPDX-License-Identifier: MIT
"""Issue #559: `mosaic.read_image` reads the FREQ axis in its CUNIT (Hz when
absent) at the plane's pixel, and refuses an image with more than one plane
with a MosaicError naming the file."""

import numpy as np
import pytest

pytest.importorskip("scipy")
import test_gc_mosaic as gcm
from astropy.coordinates import SkyCoord
from astropy.io import fits
from rang import mosaic

CENTRE = SkyCoord(266.25, -28.94, unit="deg")


def _image(tmp_path, edit=None, planes=1):
    tmp_path = tmp_path / f"case{len(list(tmp_path.iterdir()))}"
    tmp_path.mkdir()
    path = tmp_path / "p-image.fits"
    gcm.write_pointing(path, CENTRE)
    with fits.open(path) as hdul:
        header, data = hdul[0].header.copy(), hdul[0].data
    if edit:
        edit(header)
    if planes > 1:
        data = np.repeat(data, planes, axis=0)
    out = tmp_path / "edited-image.fits"
    fits.writeto(out, data, header)
    return path, out


def test_hz_headers_are_read_as_before(tmp_path):
    path, _ = _image(tmp_path)
    assert mosaic.read_image(path)[3] == gcm.FREQ_MHZ
    _, out = _image(tmp_path, lambda h: h.__setitem__("CUNIT3", "Hz"))
    assert mosaic.read_image(out)[3] == gcm.FREQ_MHZ


@pytest.mark.parametrize("unit, scale", [("GHz", 1e-9), ("MHz", 1e-6), ("kHz", 1e-3)])
def test_cunit_scales_the_frequency(tmp_path, unit, scale):
    def edit(h):
        h["CUNIT3"] = unit
        h["CRVAL3"] = gcm.FREQ_MHZ * 1e6 * scale
        h["CDELT3"] = 856e6 * scale

    _, out = _image(tmp_path, edit)
    assert mosaic.read_image(out)[3] == pytest.approx(gcm.FREQ_MHZ, rel=1e-12)


def test_the_plane_frequency_is_at_its_pixel(tmp_path):
    def edit(h):
        h["CRPIX3"] = 2.0
        h["CRVAL3"] = gcm.FREQ_MHZ * 1e6 + 1e6

    _, out = _image(tmp_path, edit)  # CDELT3 856 MHz: pixel 1 is 1e6 - 856e6 lower
    assert mosaic.read_image(out)[3] == pytest.approx(gcm.FREQ_MHZ + 1 - 856)


def test_a_non_frequency_cunit_is_refused(tmp_path):
    _, out = _image(tmp_path, lambda h: h.__setitem__("CUNIT3", "deg"))
    with pytest.raises(mosaic.MosaicError, match="CUNIT3 = 'deg'"):
        mosaic.read_image(out)


def test_a_cube_is_refused_naming_the_file(tmp_path):
    _, out = _image(tmp_path, planes=3)
    with pytest.raises(mosaic.MosaicError, match="edited-image.fits.*one plane per"):
        mosaic.read_image(out)
