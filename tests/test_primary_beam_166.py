# SPDX-License-Identifier: MIT
"""Issue #166: `image.primary_beam` writes <name>-pb.fits and
<name>-image-pb.fits per channel and MFS from the image stage; off by
default, which leaves the stage, its files and its hash as before."""

import json
from pathlib import Path

import numpy as np
import pytest
from snel import core_config, mosaic
from test_w2_commands import cli, make_ms, pytestmark, write_config  # noqa: F401

pytest.importorskip("scipy")
fits = pytest.importorskip("astropy.io.fits")


def _summary(ms):
    run = Path(str(ms) + ".snel-run")
    return json.loads((run / "image" / "summary.json").read_text("utf-8"))


def test_off_by_default_and_the_hash_is_unchanged(tmp_path):
    default, _ = core_config.resolve({"version": 1})
    off, _ = core_config.resolve(
        {"version": 1, "image": {"primary_beam": "none", "primary_beam_limit": 0.005}}
    )
    on, _ = core_config.resolve({"version": 1, "image": {"primary_beam": "mauch"}})
    for stage in ("image", "selfcal"):
        assert core_config.stage_hash(off, stage) == core_config.stage_hash(
            default, stage
        )
    assert core_config.stage_hash(on, "image") != core_config.stage_hash(
        default, "image"
    )
    bad, _ = core_config.resolve(
        {"version": 1, "image": {"primary_beam": "mauch", "pol": "IQUV"}}
    )
    paths = {r.path for r in core_config.refusals(bad, ["image"])}
    assert "image.primary_beam" in paths


@pytest.mark.parametrize("beam", ["mauch", "katbeam"])
def test_the_stage_writes_the_beam_and_the_corrected_images(tmp_path, beam):
    if beam == "katbeam":
        pytest.importorskip("katbeam")
    ms = make_ms(tmp_path / "x.ms")
    config = write_config(
        tmp_path,
        f"  channels_out: 2\n  primary_beam: {beam}\n  primary_beam_limit: 0.3\n"
        "run: {stages: [image]}\n",
    )
    cli("run", config, ms)
    (record,) = _summary(ms)["images"]
    pb = record["primary_beam"]
    assert pb["beam"] == beam and pb["limit"] == 0.3
    prefix = Path(record["argv"][record["argv"].index("-name") + 1])
    want = {
        f"{prefix.name}-{part}"
        for base in ("0000", "0001", "MFS")
        for part in (f"{base}-pb.fits", f"{base}-image-pb.fits")
    }
    assert set(pb["files"]) == want
    assert not want & set(record["files"])  # kept apart from gemclean's
    beams = {}
    for base in ("0000", "0001", "MFS"):
        image = prefix.with_name(f"{prefix.name}-{base}-image.fits")
        b = fits.getdata(prefix.with_name(f"{prefix.name}-{base}-pb.fits"))
        corrected = fits.getdata(
            prefix.with_name(f"{prefix.name}-{base}-image-pb.fits")
        )
        data = fits.getdata(image)
        assert b.shape == data.shape == corrected.shape
        header = fits.getheader(image)
        n = header["NAXIS1"]
        assert b[0, 0, n // 2, n // 2] == pytest.approx(1.0, abs=1e-3)
        keep = b >= 0.3
        assert np.all(np.isnan(corrected[~keep]))
        np.testing.assert_allclose(
            corrected[keep], (data[keep] / b[keep]).astype(np.float32), rtol=1e-6
        )
        beams[base] = (b.astype(np.float64), header)
    # A channel's beam is the beam at its frequency; MFS the weighted mean.
    plane, wcs, _, freq = mosaic.read_image(
        prefix.with_name(f"{prefix.name}-0000-image.fits")
    )
    rows, cols = np.indices(plane.shape)
    r = mosaic.separation_deg(wcs, mosaic.pointing_centre(wcs), rows, cols)
    want0 = mosaic.beam_function(beam)(r, freq)
    np.testing.assert_allclose(beams["0000"][0][0, 0], want0, atol=1e-6)
    w = [beams[k][1]["WSCIMGWG"] for k in ("0000", "0001")]
    mfs = (w[0] * beams["0000"][0] + w[1] * beams["0001"][0]) / sum(w)
    np.testing.assert_allclose(beams["MFS"][0], mfs, atol=1e-6)


def test_pixels_below_the_limit_are_blank(tmp_path):
    from astropy import units as u
    from astropy.coordinates import SkyCoord
    from test_gc_mosaic import write_pointing

    write_pointing(tmp_path / "p-image.fits", SkyCoord(266.4 * u.deg, -28.9 * u.deg))
    written = mosaic.pb_images(tmp_path / "p", "mauch", limit=0.5)
    assert set(written) == {"p-pb.fits", "p-image-pb.fits"}
    b = fits.getdata(tmp_path / "p-pb.fits")
    corrected = fits.getdata(tmp_path / "p-image-pb.fits")
    assert (b < 0.5).any() and (b >= 0.5).any()
    assert np.all(np.isnan(corrected[b < 0.5]))
    assert np.all(np.isfinite(corrected[b >= 0.5]))
