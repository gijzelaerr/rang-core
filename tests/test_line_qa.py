# SPDX-License-Identifier: MIT
"""Step L13 (#216): `rang-core line qa`: the predicted natural Stokes I
noise is the noise of a naturally weighted sum of simulated visibilities,
and the per-plane rms, mean, flag fraction and channel matching."""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest
from rang import core_cli, core_ms, core_ms_write, line_qa

fits = pytest.importorskip("astropy.io.fits")
ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "w1_writeback", ROOT / "examples/w1_writeback.py"
)
w1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w1)


def test_predicted_noise_is_that_of_a_natural_weighted_sum():
    rng = np.random.default_rng(11)
    nvis, trials = 300, 4000
    sigma = rng.uniform(0.5, 3.0, (nvis, 2))  # per hand, per real/imag part
    weight = 1 / sigma**2
    flag = np.zeros((nvis, 1, 2), bool)
    w_i = line_qa.stokes_i_weight(weight[:, None, :], flag, [9, 12])[:, 0]
    noise = rng.standard_normal((trials, nvis, 2, 2)) * sigma[None, :, :, None]
    vis = noise[..., 0] + 1j * noise[..., 1]
    v_i = (vis[..., 0] + vis[..., 1]) / 2
    image = (w_i * v_i.real).sum(axis=1) / w_i.sum()  # the phase centre pixel
    predicted = 1 / np.sqrt(w_i.sum())
    assert image.std() == pytest.approx(predicted, rel=0.05)


def test_flagged_hand_drops_the_visibility_and_stokes_i_column():
    w = np.ones((2, 1, 2))
    flag = np.array([[[False, True]], [[False, False]]])
    assert line_qa.stokes_i_weight(w, flag, [9, 12]).tolist() == [[0.0], [2.0]]
    assert line_qa.stokes_i_weight(w[..., :1], flag[..., :1], [1]).tolist() == [
        [1],
        [1],
    ]
    with pytest.raises(line_qa.QaError):
        line_qa.stokes_i_weight(w, flag, [10, 11])


def make_ms(path, nchan=8, nrow=60):
    ms = w1.make_ms(path, nrow, nchan, flag="tiled")
    flag = np.zeros((nrow, nchan, 4), bool)
    flag[:, 3, :] = True  # channel 3 fully flagged
    flag[:30, 5, 0] = True  # half of XX on channel 5
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("FLAG", flag)
        t.putcol("FLAG_ROW", np.zeros(nrow, bool))
        t.putcol("WEIGHT", np.full((nrow, 4), 2.0, np.float32))
    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as s:
        freq = np.asarray(s.getcol("CHAN_FREQ")[0], float)
        width = float(s.getcol("CHAN_WIDTH")[0][0])
    return ms, freq, width


def write_cube(path, planes, f0, df):
    h = fits.Header()
    h["CTYPE3"], h["CRVAL3"], h["CDELT3"], h["CRPIX3"] = "FREQ", f0, df, 1.0
    fits.PrimaryHDU(planes[None].astype(np.float32), h).writeto(path)


def test_cube_against_ms_channels_and_groups(tmp_path):
    ms, freq, width = make_ms(tmp_path / "x.ms")
    rng = np.random.default_rng(2)
    planes = rng.standard_normal((4, 64, 64)) * np.arange(1, 5)[:, None, None]
    planes[1] += 0.25  # a continuum residual on plane 1
    # Four planes of two MS channels each (channels-out 4).
    write_cube(tmp_path / "c.fits", planes, (freq[0] + freq[1]) / 2, 2 * width)
    rec = line_qa.write(tmp_path / "c.fits", tmp_path / "qa.json", ms)
    ch = rec["channels"]
    nrow = 60
    w_i = 4 / (1 / 2 + 1 / 2)  # 2 per visibility
    # Plane 0: channels 0-1, every row; plane 1: channel 2 only (3 flagged);
    # plane 2: channel 4 and half of channel 5 (XX flagged on 30 rows).
    want_sum = [2 * nrow * w_i, nrow * w_i, (nrow + 30) * w_i, 2 * nrow * w_i]
    assert np.allclose(ch["predicted"], 1 / np.sqrt(want_sum))
    assert ch["flagged"] == pytest.approx([0, 0.5, 30 / (4 * nrow), 0])
    assert ch["mean"][1] == pytest.approx(planes[1].astype(np.float32).mean(), rel=1e-5)
    assert np.allclose(ch["rms"], np.arange(1, 5), rtol=0.1)
    assert rec["summary"]["planes"] == 4 and "median_ratio" in rec["summary"]
    assert json.loads((tmp_path / "qa.json").read_text())["schema"] == "rang.line-qa"


def test_command_line(tmp_path):
    ms, freq, width = make_ms(tmp_path / "x.ms")
    write_cube(tmp_path / "c.fits", np.ones((8, 8, 8)), freq[0], width)
    rec = core_cli.dispatch(["line", "qa", str(tmp_path / "c.fits"), "--ms", str(ms)])
    assert rec["summary"]["planes"] == 8
    assert (tmp_path / "c-qa.json").is_file()
