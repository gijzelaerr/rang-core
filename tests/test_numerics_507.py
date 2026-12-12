# SPDX-License-Identifier: MIT
"""Issue #507 (research/ingest-numerics-381-382.md, addendum 2026-12-12):
the calibrate solves count the non-finite cells they flag, and the gridders
called from Python refuse a non-finite uvw on a row that carries weight,
while `core_imaging`'s reader flags such rows as gemclean's reader does
(#381)."""

import json
import shutil
from pathlib import Path

import numpy as np
import pytest
import test_cal_delay
import test_cal_gain
import test_cal_pol
from rang import (
    cal_chain,
    cal_pol,
    core_grid,
    core_imaging,
    core_ms,
    core_ms_write,
    core_wgridder,
)
from test_c2e_calibrate import CONFIG, calibrator_ms, reference_terms
from test_w2_commands import STRATEGY, cli

needs_writer = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


# -- 1. the solves count what they flag ------------------------------------


def _poison(data, flag, seed=11):
    """NaN in about 5 % of the unflagged (row, channel) cells, every
    correlation, and in some flagged cells too; returns the poisoned data and
    the number of unflagged elements made non-finite."""
    rng = np.random.default_rng(seed)
    cells = rng.random(data.shape[:2]) < 0.05
    out = np.array(data, copy=True)
    out[cells] = np.nan
    flag = np.broadcast_to(np.asarray(flag, bool), data.shape)
    # Flagged cells that hold NaN are not counted.
    already = rng.random(data.shape[:2]) < 0.05
    out[already & flag.all(-1)] = np.inf
    return out, int(
        np.count_nonzero(np.broadcast_to(cells[..., None], data.shape) & ~flag)
    )


@pytest.mark.parametrize("solver", ["gain", "delay"])
def test_gain_and_delay_solves_count_the_cells_they_flag(solver):
    mod = test_cal_gain if solver == "gain" else test_cal_delay
    s = mod.simulate(noise=0.01)
    clean = mod.run(s)
    assert "nonfinite_cells" not in clean.settings
    s["flag"] = np.array(s["flag"], copy=True)
    s["flag"][:7] = True
    s["data"], n = _poison(s["data"], s["flag"])
    assert n > 0
    assert mod.run(s).settings["nonfinite_cells"] == n


def test_polarisation_solves_count_the_cells_they_flag():
    rng = np.random.default_rng(3)
    nant, ntime, nchan = 6, 4, 64
    a1, a2, t = test_cal_pol._array(nant, ntime)
    freq = 856e6 + 856e6 * (np.arange(nchan) + 0.5) / nchan
    model = test_cal_pol._polarised_model(len(a1), nchan, np.linspace(-1, 1.2, 4)[t])
    data = model * np.exp(0.6j) + 0.01 * rng.normal(size=model.shape)
    tb = np.zeros(len(a1), np.int64)
    loaded = test_cal_pol._loaded
    flag = np.zeros(data.shape, bool)
    nan, n = _poison(data, flag)
    for solve in (cal_pol.kcross_solve, cal_pol.xf_solve):
        assert (
            "nonfinite_cells"
            not in solve(loaded(data, model, a1, a2, tb, freq, nant)).settings
        )
        got = solve(loaded(nan, model, a1, a2, tb, freq, nant))
        assert got.settings["nonfinite_cells"] == n, solve.__name__
    model = np.zeros((len(a1), 4, 4), complex)
    model[..., 0] = model[..., 3] = 5.0
    data = model + 0.01 * rng.normal(size=model.shape)
    nan, n = _poison(data, np.zeros(data.shape, bool), seed=5)
    ones = np.ones(4)
    clean = cal_pol.df_solve(loaded(data, model, a1, a2, tb, ones, nant), refant=3)
    assert "nonfinite_cells" not in clean.settings
    got = cal_pol.df_solve(loaded(nan, model, a1, a2, tb, ones, nant), refant=3)
    assert got.settings["nonfinite_cells"] == n


def _poisoned_ms(path):
    """C2e's calibrator MS with NaN in 3 % of CAL's unflagged
    cross-correlation cells (every correlation); returns the MS and the
    number of elements made non-finite."""
    ms = calibrator_ms(path)
    with core_ms.open_table(ms) as t:
        data = t.getcol("DATA")
        flag = t.getcol("FLAG")
        flag_row = t.getcol("FLAG_ROW")
        field = t.getcol("FIELD_ID")
        a1, a2 = t.getcol("ANTENNA1"), t.getcol("ANTENNA2")
    rng = np.random.default_rng(507)
    live = ((field == 0) & ~flag_row & (a1 != a2))[:, None] & ~flag.any(-1)
    cells = live & (rng.random(live.shape) < 0.03)
    data[cells] = np.nan
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("DATA", data)
    return ms, int(cells.sum()) * data.shape[-1]


@needs_writer
def test_the_chain_reports_the_count_whole_and_in_chunks(tmp_path):
    from types import SimpleNamespace

    from test_xf_avg_fix import cal_pol_budget

    src, n = _poisoned_ms(tmp_path / "src" / "x.ms")
    terms = reference_terms()[:3]  # K, G, B on CAL
    for t in terms[:2]:  # K and G per integration, so that they chunk
        t["solint"] = "int"
    counts = []
    for name, budget in (
        ("whole", None),
        ("chunked", SimpleNamespace(chain=lambda: cal_pol_budget(2000, nrows=40))),
    ):
        ms = Path(shutil.copytree(src, tmp_path / name / "x.ms"))
        lines = []
        result = cal_chain.run(
            ms, terms, out_dir=tmp_path / name / "out", weight_column="WEIGHT",
            budget=budget, log=lines.append,
        )  # fmt: skip
        steps = result["steps"]
        counts.append([s["nonfinite_cells"] for s in steps])
        for s in steps:
            assert s["solutions"][0]["nonfinite_cells"] == s["nonfinite_cells"]
            assert "issue #507" in s["warnings"][0]
        assert sum("warning:" in line for line in lines) == len(terms)
    # K and G see every poisoned cell; B fewer, as G's per-integration
    # solutions flagged on this small array flag cells through the pre-apply.
    assert counts[0] == counts[1]
    assert counts[0][:2] == [n, n] and 0 < counts[0][2] < n
    clean = calibrator_ms(tmp_path / "clean" / "x.ms")
    result = cal_chain.run(
        clean, terms, out_dir=tmp_path / "clean" / "out", weight_column="WEIGHT"
    )
    for s in result["steps"]:
        assert "nonfinite_cells" not in s and "warnings" not in s
        assert "nonfinite_cells" not in s["solutions"][0]


@needs_writer
def test_the_calibrate_summary_reports_the_count(tmp_path):
    ms, n = _poisoned_ms(tmp_path / "x.ms")
    (tmp_path / "strategy.yaml").write_text(STRATEGY, encoding="utf-8")
    config = tmp_path / "config.yaml"
    config.write_text(CONFIG.replace("[calibrate, apply]", "[calibrate]"), "utf-8")
    state = cli("calibrate", config, ms)
    assert state["stages"]["calibrate"]["status"] == "done"
    path = ms.with_name("x.ms.rang-run") / "calibrate" / "summary.json"
    summary = json.loads(path.read_text("utf-8"))
    by_step = {s["name"]: s.get("nonfinite_cells", 0) for s in summary["steps"]}
    assert by_step["K"] == n and 0 < by_step["G"] <= n and 0 < by_step["B"] <= n
    assert summary["nonfinite_cells"] == sum(by_step.values())
    assert any("issue #507" in w for w in summary["warnings"])


# -- 2. non-finite uvw ------------------------------------------------------


def _grid_inputs(nrow=40):
    rng = np.random.default_rng(1)
    uvw = rng.normal(0, 200, (nrow, 3))
    freq = np.array([1.0e9, 1.1e9])
    data = np.ones((nrow, 2), np.complex64)
    w = np.ones((nrow, 2), np.float32)
    return uvw, freq, data, w


@pytest.mark.parametrize("gridder", ["wstack", "wgrid"])
def test_invert_refuses_non_finite_uvw_on_a_weighted_row(gridder):
    # Was a finite image with the row's weight in the wrong cell (wstack)
    # or an image of NaN (wgrid).
    uvw, freq, data, w = _grid_inputs()
    kw = {"width": 32, "height": 32, "scale_arcsec": 10.0, "gridder": gridder}
    bad = uvw.copy()
    bad[3, 1] = np.nan
    bad[9, 2] = np.inf
    with pytest.raises(ValueError, match=r"2 rows .*non-finite uvw.*row 3"):
        core_grid.invert(bad, freq, data, w, w, **kw)
    # A row without weight is never gridded: accepted, as before.
    w0 = w.copy()
    w0[[3, 9]] = 0
    got = core_grid.invert(bad, freq, data, w0, w0, **kw)
    zeroed = np.where(np.isfinite(bad), bad, 0.0)
    want = core_grid.invert(zeroed, freq, data, w0, w0, **kw)
    assert np.array_equal(got["dirty"], want["dirty"])
    assert np.array_equal(got["psf"], want["psf"])


def test_the_exact_gridder_refuses_non_finite_uvw_on_a_weighted_row():
    uvw, freq, data, w = _grid_inputs()
    bad = uvw.copy()
    bad[5, 0] = np.nan
    grid = {"pixsize_x": 1e-5, "pixsize_y": 1e-5, "epsilon": 1e-6}
    with pytest.raises(ValueError, match="non-finite uvw"):
        core_wgridder.vis2dirty(uvw=bad, freq=freq, vis=data, npix_x=32, npix_y=32,
                                **grid)  # fmt: skip
    with pytest.raises(ValueError, match="non-finite uvw"):
        core_wgridder.dirty2vis(uvw=bad, freq=freq, dirty=np.ones((32, 32)), **grid)
    mask = np.ones(data.shape, np.uint8)
    mask[5] = 0
    vis = core_wgridder.dirty2vis(
        uvw=bad, freq=freq, dirty=np.ones((32, 32)), mask=mask, **grid
    )
    assert np.isfinite(vis).all()
    core_wgridder.vis2dirty(uvw=bad, freq=freq, vis=data, wgt=w * mask, npix_x=32,
                            npix_y=32, **grid)  # fmt: skip


@needs_writer
def test_core_imaging_reader_flags_rows_with_non_finite_uvw(tmp_path):
    from rang import core_writeback
    from test_w2_commands import make_ms

    ms = make_ms(tmp_path / "x.ms")
    with core_ms.open_table(ms) as t:
        uvw = t.getcol("UVW")
        shape = t.getcol("DATA").shape
    nchan = shape[1]
    spectrum = np.random.default_rng(2).uniform(0.5, 2.0, shape).astype(np.float32)
    with core_writeback.WriteBack(ms) as session:
        session.ensure_column("WEIGHT_SPECTRUM")
        session.write("WEIGHT_SPECTRUM", 0, spectrum)
    clean = core_imaging.read_ms_inputs(ms, channels=(0, nchan))
    assert "nonfinite_uvw_rows" not in clean
    uvw[4, 1] = np.nan
    uvw[30, 0] = -np.inf
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("UVW", uvw)
    with pytest.warns(UserWarning, match="2 rows with non-finite UVW"):
        got = core_imaging.read_ms_inputs(ms, channels=(0, nchan))
    assert got["nonfinite_uvw_rows"] == 2
    assert np.isfinite(got["UVW"]).all()
    for r in (4, 30):
        assert not got["rows"][r]
        assert (got["UVW"][r] == 0).all() and (got["WEIGHT_SPECTRUM"][r] == 0).all()
    keep = np.ones(len(uvw), bool)
    keep[[4, 30]] = False
    for key in ("UVW", "WEIGHT_SPECTRUM", "rows"):
        assert np.array_equal(got[key][keep], clean[key][keep]), key
