# SPDX-License-Identifier: MIT
"""The minor-loop replay (docs/agents/dev-fixtures.md): `-replay-dump` writes
each joined channel's dirty image and 2n PSF as the deconvolution holds them,
and `-replay` deconvolves that directory with no visibilities. On a small
simulated MS: the dumped dirty is the run's dirty image, the replay cleans
the same sources, and two replays are byte-identical."""

import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "report_determinism", ROOT / "tests/test_gemclean_report_determinism.py"
)
rd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rd)

CLEAN = [
    "-size", "128", "128", "-scale", "30asec", "-niter", "2000", "-mgain", "0.8",
    "-auto-threshold", "1", "-channels-out", "2", "-join-channels",
    "-fit-spectral-pol", "2", "-multiscale", "-j", "4",
]  # fmt: skip


def _gemclean(*args):
    rd._gemclean()
    run = subprocess.run(
        [sys.executable, "-m", "snel.gemclean", *args],
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    return run.stdout


def _fits(path):
    from astropy.io import fits

    return np.asarray(fits.getdata(path), np.float64).squeeze()


def test_dump_then_replay(tmp_path):
    pytest.importorskip("astropy")
    ms = rd.make_ms(tmp_path / "sim.ms")
    dump = tmp_path / "dump"
    _gemclean(
        "-name", str(tmp_path / "img"), *CLEAN, "-weight", "briggs", "0",
        "-no-update-model-required", "-replay-dump", str(dump), str(ms),
    )  # fmt: skip
    for k in range(2):
        dirty = _fits(dump / f"replay-{k:04d}-dirty.fits")
        psf2n = _fits(dump / f"replay-{k:04d}-psf2n.fits")
        assert dirty.shape == (128, 128) and psf2n.shape == (256, 256)
        # The dump is in gridder layout; the run's FITS are transposed, f32.
        run = _fits(tmp_path / f"img-{k:04d}-dirty.fits")
        np.testing.assert_allclose(dirty.T, run, rtol=0, atol=1e-6 * np.abs(run).max())
        assert psf2n[128, 128] == pytest.approx(psf2n.max())

    outs = []
    for r in range(2):
        name = tmp_path / f"replay{r}"
        text = _gemclean("-name", str(name), *CLEAN, "-replay", str(dump))
        assert "gemclean replay: 2 channels of 128^2" in text
        report = json.loads(Path(f"{name}-replay.json").read_text())
        assert report["components"] > 0 and report["channels"] == 2
        outs.append([Path(f"{name}-{k:04d}-model.fits").read_bytes() for k in range(2)])
        residual = _fits(f"{name}-0000-residual.fits")
        assert (
            np.abs(residual).max()
            < np.abs(_fits(dump / "replay-0000-dirty.fits")).max()
        )
    assert outs[0] == outs[1]

    limited = CLEAN.copy()
    limited[limited.index("-niter") + 1] = "1"
    name = tmp_path / "limited"
    text = _gemclean("-name", str(name), *limited, "-replay", str(dump))
    report = json.loads(Path(f"{name}-replay.json").read_text())
    assert report["stop"] == "Components"
    assert report["residual_peak_abs"] > report["target_threshold"] > 0
    assert "residual_peak_abs" in text and "target_threshold" in text


@pytest.mark.parametrize(
    "column, name", [("UVW", "psf2n"), ("DATA", "dirty")], ids=["psf", "dirty"]
)
def test_replay_refuses_a_file_of_another_dump(tmp_path, column, name):
    """Two dumps with the same headers, the second of -u or of the opposite
    visibilities: with natural weights only the pixels differ (#646)."""
    fits = pytest.importorskip("astropy.io.fits")
    from snel import core_ms_write

    ms = rd.make_ms(tmp_path / "sim.ms")
    file = f"replay-0000-{name}.fits"
    for run in ("a", "b"):
        _gemclean(
            "-name", str(tmp_path / run), *CLEAN, "-weight", "natural",
            "-no-update-model-required", "-replay-dump", str(tmp_path / f"d{run}"),
            str(ms),
        )  # fmt: skip
        with core_ms_write.open_table(ms, readonly=False) as t:
            values = np.array(t.getcol(column))
            values[:, 0 if column == "UVW" else slice(None)] *= -1
            t.putcol(column, values)
    ours, theirs = tmp_path / "da" / file, tmp_path / "db" / file
    assert fits.getheader(ours) == fits.getheader(theirs)
    assert ours.read_bytes() != theirs.read_bytes()
    lines = (tmp_path / "da" / "replay-manifest.txt").read_text().splitlines()
    assert f"{hashlib.sha256(ours.read_bytes()).hexdigest()}  {file}" in lines
    ours.write_bytes(theirs.read_bytes())
    run = subprocess.run(
        [sys.executable, "-m", "snel.gemclean", "-name", str(tmp_path / "x"), *CLEAN,
         "-replay", str(tmp_path / "da")],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert run.returncode != 0
    assert f"{file} is not the file that this dump wrote" in run.stdout + run.stderr


def test_replay_refuses_an_empty_directory(tmp_path):
    rd._gemclean()
    run = subprocess.run(
        [sys.executable, "-m", "snel.gemclean", "-name", str(tmp_path / "x"), *CLEAN,
         "-replay", str(tmp_path)],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert run.returncode != 0
    assert "no replay-0000-dirty.fits" in run.stdout + run.stderr
