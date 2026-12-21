# SPDX-License-Identifier: MIT
"""Issue #560: a galactic mosaic whose pointing's cutoff disc holds a
galactic pole gets a SIN grid that holds the pole, not a CAR strip of the
whole longitude circle that leaves it out."""

import numpy as np
import pytest

pytest.importorskip("scipy")
import test_gc_mosaic as gcm
from astropy import units as u
from astropy.coordinates import SkyCoord
from astropy.wcs import WCS
from snel import mosaic


def _input(centre):
    w = WCS(naxis=2)
    w.wcs.ctype = ["RA---SIN", "DEC--SIN"]
    w.wcs.crval = [centre.icrs.ra.deg, centre.icrs.dec.deg]
    w.wcs.cdelt = [-10 / 3600, 10 / 3600]
    w.wcs.crpix = [1.0, 1.0]
    return None, w, None, 1284.0


@pytest.mark.parametrize("b", [89.5, -89.5])
def test_the_grid_holds_the_pole(b):
    # the issue's reproduction: (l, b) = (0, 89.5) deg, radius 1 deg, 10 arcsec
    centre = SkyCoord(0 * u.deg, b * u.deg, frame="galactic")
    wcs, shape = mosaic.output_wcs([_input(centre)], "galactic", 10 / 3600, [1.0])
    assert list(wcs.wcs.ctype) == ["GLON-SIN", "GLAT-SIN"]
    assert max(shape) < 800  # 2 deg at 10 arcsec, with margins
    pole = SkyCoord(0 * u.deg, np.sign(b) * 90 * u.deg, frame="galactic")
    x, y = wcs.world_to_pixel(pole)
    assert 0 <= x < shape[1] and 0 <= y < shape[0]
    # every edge point of the disc is on the grid too
    ring = centre.directional_offset_by(
        np.linspace(0, 2 * np.pi, 37) * u.rad, 1 * u.deg
    )
    xs, ys = wcs.world_to_pixel(ring)
    assert xs.min() >= 0 and ys.min() >= 0
    assert xs.max() < shape[1] and ys.max() < shape[0]


def test_away_from_the_poles_the_grid_is_car_as_before():
    centre = SkyCoord(0 * u.deg, 88.0 * u.deg, frame="galactic")  # 2 deg off
    wcs, _ = mosaic.output_wcs([_input(centre)], "galactic", 10 / 3600, [1.0])
    assert list(wcs.wcs.ctype) == ["GLON-CAR", "GLAT-CAR"]
    assert wcs.wcs.crval[1] == 0.0


def test_a_source_at_the_pole_is_recovered(tmp_path, monkeypatch):
    pole = SkyCoord(0 * u.deg, 90 * u.deg, frame="galactic")
    centre = SkyCoord(30 * u.deg, 89.8 * u.deg, frame="galactic")
    monkeypatch.setattr(gcm, "SOURCE", pole.icrs)
    path = tmp_path / "p-image.fits"
    gcm.write_pointing(path, centre.icrs)
    plane, _, wcs = mosaic.mosaic(
        tmp_path / "m.fits", [path], beam_name="mauch", frame="galactic"
    )
    assert max(plane.shape) < 2 * gcm.N
    x, y = wcs.world_to_pixel(pole)
    peak = plane[round(float(y)), round(float(x))]
    assert peak == pytest.approx(gcm.FLUX, rel=2e-2)
