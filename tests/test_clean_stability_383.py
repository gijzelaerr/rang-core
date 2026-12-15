# SPDX-License-Identifier: MIT
"""Issue #383: gemclean's research-only input perturbation and
`rang-core stability` (research/clean-stability-383.md)."""

import json

import numpy as np
import pytest
from rang import stability
from test_w2_commands import make_ms, pytestmark  # noqa: F401

pytest.importorskip("astropy.io.fits")

ARGS = ["-size", "64", "64", "-scale", "20asec", "-niter", "50", "-data-column", "DATA"]


def test_zero_amplitude_is_identical_and_a_change_moves_the_image(tmp_path):
    ms = make_ms(tmp_path / "x.ms")
    report = stability.run(1, tmp_path / "zero", 0.0, [*ARGS, str(ms)])
    assert report["restored"]["identical"]
    assert report["model_flux"]["max_abs_change_fraction"] in (0.0, None)
    log = (tmp_path / "zero" / "run-1.log").read_text()
    assert "RANG_GEMCLEAN_PERTURB" in log
    assert "RANG_GEMCLEAN_PERTURB" not in (tmp_path / "zero" / "run-0.log").read_text()
    report = stability.run(2, tmp_path / "moved", 1e-3, [*ARGS, str(ms)])
    assert not report["restored"]["identical"]
    assert np.isfinite(report["restored"]["std_max_sigma"])
    saved = json.loads((tmp_path / "moved" / "stability.json").read_text())
    assert saved["k"] == 2 and saved["amplitude"] == 1e-3
    assert "-no-update-model-required" in saved["gemclean_args"]
    assert (tmp_path / "moved" / "stability-std.fits").is_file()


def test_refusals(tmp_path):
    with pytest.raises(stability.StabilityError, match="-name"):
        stability.run(1, tmp_path, 0.0, ["-name", "x"])
    with pytest.raises(stability.StabilityError, match="at least 1"):
        stability.run(0, tmp_path, 0.0, [])
    with pytest.raises(stability.StabilityError, match="amplitude"):
        stability.run(1, tmp_path, -1.0, [])
    with pytest.raises(SystemExit):
        stability.main(["1", "--out", str(tmp_path)])
