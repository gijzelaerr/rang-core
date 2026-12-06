# SPDX-License-Identifier: MIT
"""TS-V (issue #62, research/ts-v-62.md): Stokes V light curves. A small
version of the TS-V simulation is written inside the test (8 antennas, 16
channels, 30 integrations); the frozen sets are not."""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest
from rang import core, core_cli, core_ms_write
from rang import lightcurve as lc

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"examples/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)

sim = _load("ts_v_sim")
measure = _load("ts_v_measure")
GROUPS = 4


@pytest.fixture(scope="module")
def small(tmp_path_factory):
    out = tmp_path_factory.mktemp("tsv")
    ms = sim.main(
        ["tsv-dev", str(out), "--ntime", "30", "--nant", "8", "--nchan", "16",
         "--groups", str(GROUPS)]
    )  # fmt: skip
    truth = json.loads((out / "tsv-dev.truth.json").read_text(encoding="utf-8"))
    return ms, out / "tsv-dev.truth.json", truth


def positions(truth):
    return [(s["name"], s["ra_deg"], s["dec_deg"]) for s in truth["sources"]]


def test_extension_has_the_binding():
    assert hasattr(core.extension(), "lightcurve_stokes")


def test_stokes_v_matches_the_numpy_rule():
    rng = np.random.default_rng(62)
    shape = (50, 7, 4)
    data = (rng.standard_normal(shape) + 1j * rng.standard_normal(shape)).astype(
        np.complex64
    )
    data[3, 2, 1] = np.nan
    weights = rng.uniform(0.5, 2.0, shape).astype(np.float32)
    flags = rng.random(shape) < 0.1
    vis, weight = lc.stokes(data, weights, flags, "V")
    ref_vis, ref_weight = measure.stokes_v(data, weights, flags)
    assert np.array_equal(vis, ref_vis)
    assert np.array_equal(weight, ref_weight)
    assert weight[3, 2] == 0.0 and vis[3, 2] == 0
    # I is the I path unchanged.
    vi, wi = lc.stokes(data, weights, flags, "I")
    from rang import core_weights

    vi2, wi2 = core_weights.stokes_i(data, weights, flags)
    assert np.array_equal(vi, vi2) and np.array_equal(wi, wi2)
    with pytest.raises(lc.LightcurveError):
        lc.stokes(data, weights, flags, "Q")


def test_v_of_a_sky_coherency():
    # XX = I + Q, XY = U + iV, YX = U - iV, YY = I - Q.
    i, q, u, v = 1.0, 0.25, -0.5, 0.125
    data = np.array([[i + q, u + 1j * v, u - 1j * v, i - q]], np.complex64)
    w = np.array([[1.0, 2.0, 3.0, 4.0]], np.float32)
    vis, weight = lc.stokes(data, w, np.zeros(w.shape, bool), "V")
    assert vis[0] == np.complex64(v) and weight[0] == 8.0


@pytest.mark.parametrize("weights", ["ms", "unit"])
def test_v_light_curves_match_the_numpy_oracle(small, tmp_path, weights):
    ms, truth_path, truth = small
    result = lc.light_curves(
        ms,
        positions(truth),
        field=3,
        size=256,
        scale_arcsec=8.0,
        channels_out=GROUPS,
        weights=weights,
        polarization="V",
    )
    assert result["settings"]["polarization"] == "V"
    lc.write_outputs(result, tmp_path / "lc")
    res = measure.score(ms, truth_path, tmp_path / "lc")
    for gate in ("V2a", "D1", "D4", "D5"):
        assert res[gate]["pass"], (gate, res[gate])
    assert res["D5"]["empty_groups"] == [GROUPS - 1]
    assert res["V2a"]["max_over_sigma"] < 1e-6


def test_teeth_show_their_differences(small, tmp_path):
    ms, _truth_path, truth = small
    result = lc.light_curves(
        ms, positions(truth), field=3, images=False, channels_out=GROUPS,
        weights="ms", polarization="V",
    )  # fmt: skip
    lc.write_outputs(result, tmp_path / "lc")
    o = measure.oracle(
        ms,
        truth,
        json.loads((tmp_path / "lc" / "lightcurve.json").read_text(encoding="utf-8")),
        GROUPS,
        [
            ("sign", {"sign": -1.0}),
            ("rule", {"rule": "i"}),
            ("fr", {"flag_row": False}),
        ],
    )
    for name in ("sign", "rule", "fr"):
        assert not np.allclose(o["variants"][name]["band"], o["dft_band"], atol=1e-9)
    assert truth["flag_row_rows"] > 0 and truth["unflagged_cells_in_flag_rows"] > 0


def test_default_stays_stokes_i(small):
    ms, _, truth = small
    kw = {"field": 3, "images": False, "channels_out": GROUPS}
    default = lc.light_curves(ms, positions(truth), **kw)
    explicit = lc.light_curves(ms, positions(truth), polarization="I", **kw)
    assert default["settings"]["polarization"] == "I"
    for key in ("flux_jy", "dynspec_flux_jy", "weight_sum"):
        assert np.array_equal(
            np.array(default[key]), np.array(explicit[key]), equal_nan=True
        )
    v = lc.light_curves(ms, positions(truth), polarization="V", **kw)
    assert v["flux_jy"] != default["flux_jy"]
    with pytest.raises(lc.LightcurveError):
        lc.light_curves(ms, positions(truth), polarization="U", **kw)


def test_command_line_stokes_v_writes_stokes_4(small, tmp_path):
    from astropy.io import fits

    ms, _, truth = small
    out = tmp_path / "cli"
    s = truth["sources"][0]
    core_cli.dispatch(
        ["lightcurve", str(ms), "--field", "3", "--position",
         f"{s['name']}={s['ra_deg']},{s['dec_deg']}", "--size", "128", "--scale",
         "8asec", "--stokes", "V", "--fits", "--out", str(out)]
    )  # fmt: skip
    data = json.loads((out / "lightcurve.json").read_text(encoding="utf-8"))
    assert data["settings"]["polarization"] == "V"
    with fits.open(out / "snapshots" / "snapshot-t0000-dirty.fits") as h:
        assert h[0].header["CRVAL4"] == 4.0
