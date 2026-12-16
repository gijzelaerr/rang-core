# SPDX-License-Identifier: MIT
"""Issue #545: `mosaic.output_wcs` takes the midpoint of a circular
longitude. A mosaic across RA 0h (icrs) or l = 180 deg (galactic) must be
centred on its pointings and recover the source between them, as the pair
at RA 266 deg in test_gc_mosaic does."""

import numpy as np
import pytest

pytest.importorskip("scipy")
import test_gc_mosaic as gcm
from astropy import units as u
from astropy.coordinates import SkyCoord
from rang import mosaic

CASES = {
    # RA 359.85 and 0.15 deg: across 0h
    "icrs": (SkyCoord(359.85 * u.deg, -28.94 * u.deg), SkyCoord(0.15 * u.deg, -28.94 * u.deg)),
    # l = 179.85 and 180.15 deg, b = 0: across the galactic wrap at 180
    "galactic": (
        SkyCoord(179.85 * u.deg, 0.0 * u.deg, frame="galactic").icrs,
        SkyCoord(180.15 * u.deg, 0.0 * u.deg, frame="galactic").icrs,
    ),
}  # fmt: skip


@pytest.mark.parametrize("frame", ["icrs", "galactic"])
def test_a_mosaic_across_the_wrap_is_centred_on_its_pointings(
    tmp_path, monkeypatch, frame
):
    a, b = CASES[frame]
    # the source halfway between the pointings
    source = a.directional_offset_by(a.position_angle(b), a.separation(b) / 2)
    monkeypatch.setattr(gcm, "SOURCE", source)
    paths = []
    for i, c in enumerate((a, b)):
        p = tmp_path / f"p{i}-image.fits"
        gcm.write_pointing(p, c)
        paths.append(p)
    plane, den, wcs = mosaic.mosaic(
        tmp_path / "m.fits", paths, beam_name="mauch", frame=frame
    )
    # a grid the size of two pointings, not of half the sky
    assert max(plane.shape) < 3 * gcm.N
    centre = wcs.pixel_to_world((plane.shape[1] - 1) / 2, (plane.shape[0] - 1) / 2)
    assert centre.icrs.separation(source).deg < 0.2
    x, y = wcs.world_to_pixel(source)
    peak = plane[round(float(y)), round(float(x))]
    assert peak == pytest.approx(gcm.FLUX, rel=2e-2)
    bsum = sum(
        gcm.gc.beam_mauch(source.separation(c).deg, gcm.FREQ_MHZ) ** 2 for c in (a, b)
    )
    assert den[round(float(y)), round(float(x))] == pytest.approx(bsum, rel=2e-2)
    assert np.isfinite(peak)
