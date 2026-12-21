# SPDX-License-Identifier: MIT
"""Issue #167: `image.alpha_pb` writes <name>-alpha-pb.fits and its error map,
the spectral index fitted over the beam-corrected channel images
(research/pb-alpha-167.md); off by default, which leaves the stage and its
hash as before."""

import json
from pathlib import Path

import numpy as np
import pytest
from snel import core_config, mosaic
from test_w2_commands import cli, make_ms, pytestmark, write_config  # noqa: F401

pytest.importorskip("scipy")
fits = pytest.importorskip("astropy.io.fits")


def test_spectral_index_recovers_a_power_law_and_drops_faint_channels():
    nu = np.array([900.0, 1100.0, 1300.0, 1500.0, 1700.0])
    nu0, alpha = 1284.0, -0.7
    beam = np.array([0.9, 0.7, 0.5, 0.35, 0.2])[:, None, None]
    corrected = (2.0 * (nu / nu0) ** alpha)[:, None, None] * np.ones((5, 2, 3))
    apparent = corrected * beam
    sigma = np.full(5, 0.01)
    mask = np.ones((2, 3), bool)
    a, e = mosaic.spectral_index(apparent, corrected, sigma, nu, nu0, mask)
    np.testing.assert_allclose(a, alpha, atol=1e-12)
    assert np.all(e > 0)
    # Two channels under 3 sigma leave three: still fitted; three leave two: NaN.
    faint = apparent.copy()
    faint[-2:] = 0.02
    a, _ = mosaic.spectral_index(faint, corrected, sigma, nu, nu0, mask)
    np.testing.assert_allclose(a, alpha, atol=1e-12)
    faint[-3:] = 0.02
    a, e = mosaic.spectral_index(faint, corrected, sigma, nu, nu0, mask)
    assert np.all(np.isnan(a)) and np.all(np.isnan(e))
    # Masked pixels are NaN.
    mask[0, 0] = False
    a, _ = mosaic.spectral_index(apparent, corrected, sigma, nu, nu0, mask)
    assert np.isnan(a[0, 0]) and np.isfinite(a[1, 1])


def test_off_by_default_and_refusals():
    default, _ = core_config.resolve({"version": 1})
    off, _ = core_config.resolve(
        {"version": 1, "image": {"alpha_pb": False, "alpha_snr": 10.0}}
    )
    for stage in ("image", "selfcal"):
        assert core_config.stage_hash(off, stage) == core_config.stage_hash(
            default, stage
        )
    for image in (
        {"alpha_pb": True, "channels_out": 4},
        {"alpha_pb": True, "primary_beam": "mauch"},
        {"alpha_pb": True, "primary_beam": "mauch", "channels_out": 4, "alpha_snr": 0},
    ):
        bad, _ = core_config.resolve({"version": 1, "image": image})
        paths = {r.path for r in core_config.refusals(bad, ["image"])}
        assert paths & {"image.alpha_pb", "image.alpha_snr"}, image
    good, _ = core_config.resolve(
        {
            "version": 1,
            "image": {"alpha_pb": True, "primary_beam": "mauch", "channels_out": 4},
        }
    )
    paths = {r.path for r in core_config.refusals(good, ["image"])}
    assert not paths & {"image.alpha_pb", "image.alpha_snr"}


def test_the_stage_writes_the_alpha_map(tmp_path):
    ms = make_ms(tmp_path / "x.ms")
    config = write_config(
        tmp_path,
        "  channels_out: 2\n  primary_beam: mauch\n  alpha_pb: true\n"
        "  alpha_snr: 0.001\nrun: {stages: [image]}\n",
    )
    cli("run", config, ms)
    run = Path(str(ms) + ".snel-run")
    (record,) = json.loads((run / "image" / "summary.json").read_text("utf-8"))[
        "images"
    ]
    prefix = Path(record["argv"][record["argv"].index("-name") + 1])
    files = record["primary_beam"]["files"]
    for suffix in ("-alpha-pb.fits", "-alpha-pb-error.fits"):
        assert prefix.name + suffix in files
        data = fits.getdata(prefix.with_name(prefix.name + suffix))
        assert (
            data.shape
            == fits.getdata(prefix.with_name(prefix.name + "-MFS-image.fits")).shape
        )
