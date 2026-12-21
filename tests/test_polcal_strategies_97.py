# SPDX-License-Identifier: MIT
"""Issue #97 (research/polcal-strategies-97.md): CASA's polcal strategies for
a calibrator of unknown polarisation. `Xfparang+QU` fits the cross-hand
phase per channel and the calibrator's Q, U from parallactic coverage;
`Dflls` is snelkat's Df solve written as `DfLLS Jones`, applied by its full
inverse, with no reference antenna on a polarised calibrator. The parity
with CASA 6.7.6 is the note's oracle run (research/results/polcal-97/), not
a unit test."""

import copy
from pathlib import Path

import numpy as np
import pytest
from snel import cal_apply, cal_pol, core_config, core_ms_write, core_pipeline
from snel.formats import caltable

pytest.importorskip("snel._core")


def _loaded(data, model, a1, a2, time, angle, nant, nchan):
    nrow = data.shape[0]
    return cal_pol.Loaded(
        ms=Path("unit.ms"),
        field_id=0,
        rows=np.arange(nrow),
        cols={
            "ANTENNA1": a1,
            "ANTENNA2": a2,
            "TIME": time,
            "SCAN_NUMBER": np.ones(nrow, int),
        },
        data=np.ascontiguousarray(data, np.complex64),
        model=np.ascontiguousarray(model, np.complex64),
        weights=np.ones(data.shape, np.float32),
        flag=np.zeros(data.shape, bool),
        flag_row=np.zeros(nrow, bool),
        freq=1.0e9 + 1.0e6 * np.arange(nchan),
        nant=nant,
        names=[f"m{a:03d}" for a in range(nant)],
        positions=np.arange(3 * nant, dtype=float).reshape(nant, 3),
        time_bin=np.zeros(nrow, np.int64),
        keys=[(0, 0)],
        angles=(angle, angle),
    )


def _array(nant=8, ntime=12):
    a1, a2 = np.triu_indices(nant, 1)
    nbl = len(a1)
    t = np.repeat(np.arange(ntime), nbl)
    pa = np.linspace(-1.2, 1.2, ntime)[t]
    return np.tile(a1, ntime), np.tile(a2, ntime), t, pa


def test_xfparang_qu_recovers_the_phase_and_q_u():
    rng = np.random.default_rng(97)
    nant, nchan = 8, 16
    a1, a2, t, pa = _array(nant)
    nrow = len(a1)
    i_jy, q, u = 10.0, 0.04, 0.09
    x = 0.3 + 0.5 * np.arange(nchan) / nchan
    offset = 0.002 * np.cos(np.arange(nchan))  # leakage's offset per channel
    s2, c2 = np.sin(2 * pa)[:, None], np.cos(2 * pa)[:, None]
    cross = i_jy * (-q * s2 + u * c2 + offset[None]) * np.exp(1j * x)[None]
    noise = 0.01 * (rng.standard_normal((nrow, nchan, 4))
                    + 1j * rng.standard_normal((nrow, nchan, 4)))  # fmt: skip
    data = np.zeros((nrow, nchan, 4), complex) + noise
    data[..., 0] += i_jy
    data[..., 3] += i_jy
    data[..., 1] += cross
    data[..., 2] += np.conj(cross)
    model = np.zeros_like(data)
    model[..., 0] = model[..., 3] = i_jy
    ld = _loaded(data, model, a1, a2, 8.0 * t, pa, nant, nchan)
    sol = cal_pol.xfparang_qu_solve(ld)
    assert sol.ok.all()
    assert np.abs(np.angle(sol.x[0] * np.exp(-1j * x))).max() < 0.01
    assert abs(sol.q[0] - q) < 1e-3 and abs(sol.u[0] - u) < 1e-3


def test_xfparang_qu_needs_three_times():
    nant, nchan = 6, 4
    a1, a2, t, pa = _array(nant, ntime=2)
    data = np.ones((len(a1), nchan, 4), complex)
    ld = _loaded(data, data.copy(), a1, a2, 8.0 * t, pa, nant, nchan)
    assert not cal_pol.xfparang_qu_solve(ld).ok.any()


def _jones(d):
    one = np.ones(d.shape[:-1], complex)
    return np.stack([one, d[..., 0], d[..., 1], one], -1).reshape(d.shape[:-1] + (2, 2))


def _polarised(nant=8, nchan=3, seed=7):
    """Noiseless data of a polarised point source with leakages on every
    antenna, the refant's too, over a turn of the parallactic angle."""
    rng = np.random.default_rng(seed)
    a1, a2, t, pa = _array(nant)
    nrow = len(a1)
    i_jy, q, u = 1.0, 0.05, 0.08
    m = np.array([i_jy + q, u, u, i_jy - q], complex)
    model = cal_pol.rotate(np.broadcast_to(m, (nrow, nchan, 4)).copy(), pa, pa)
    d = 0.02 * (rng.standard_normal((nant, nchan, 2))
                + 1j * rng.standard_normal((nant, nchan, 2)))  # fmt: skip
    mm = model.reshape(nrow, nchan, 2, 2)
    jp, jq = _jones(d[a1]), _jones(d[a2])
    data = (jp @ mm @ np.conj(np.swapaxes(jq, -1, -2))).reshape(nrow, nchan, 4)
    return _loaded(data, model, a1, a2, 8.0 * t, pa, nant, nchan), d


def test_dflls_without_a_refant_solves_the_absolute_leakages():
    ld, d = _polarised()
    sol = cal_pol.df_solve(ld, refant=None, minsnr=0.0, minblperant=1)
    got = sol.d[0]  # (chan, ant, 2)
    assert np.abs(got - np.transpose(d, (1, 0, 2))).max() < 2e-3
    assert (sol.refant_used == -1).all()
    # With the refant, CASA's subtractive reference: d_x of antenna 0 is 0.
    ref = cal_pol.df_solve(ld, refant=0, minsnr=0.0, minblperant=1).d[0]
    assert np.abs(ref[:, 0, 0]).max() == 0
    shift = got[:, :1, 0]
    assert np.abs(ref[..., 0] - (got[..., 0] - shift)).max() < 1e-9
    assert np.abs(ref[..., 1] - (got[..., 1] + np.conj(shift))).max() < 1e-9


def test_no_refant_on_an_unpolarised_calibrator_is_refused():
    ld, _ = _polarised()
    ld.model = np.zeros_like(ld.model)
    ld.model[..., 0] = ld.model[..., 3] = 1.0
    with pytest.raises(ValueError, match="need a refant"):
        cal_pol.df_solve(ld, refant=None)
    with pytest.raises(ValueError, match="poltype"):
        cal_pol.df("unit.ms", field_id=0, poltype="Dfx")
    with pytest.raises(ValueError, match="only poltype Dflls"):
        cal_pol.df("unit.ms", field_id=0, refant=None)


def _dflls_table(tmp_path, nant, nchan, d, flags=None):
    from test_w2_commands import make_ms

    if not core_ms_write.has_creator():
        pytest.skip("extension built without the table writer")
    ms = make_ms(tmp_path / "x.ms")
    sub = caltable.subtables_from_ms(ms, single_channel=False)
    values = np.transpose(d, (0, 1, 2))[None]  # (time, ant, chan, 2)
    table = caltable.from_gains(
        "DfLLS", [100.0], list(range(nant)), values,
        None if flags is None else flags[None], subtables=sub,
    )  # fmt: skip
    return table, sub["SPECTRAL_WINDOW"]["CHAN_FREQ"][0][:nchan]


def test_dflls_applies_by_its_full_inverse_in_both_kernels(tmp_path):
    from test_w2_commands import NANT, NCHAN

    rng = np.random.default_rng(3)
    nant, nchan = NANT, NCHAN
    d = 0.03 * (rng.standard_normal((nant, nchan, 2))
                + 1j * rng.standard_normal((nant, nchan, 2)))  # fmt: skip
    flags = np.zeros(d.shape, bool)
    flags[2, :, 1] = True  # antenna 2's d_y bad in every channel
    table, freq = _dflls_table(tmp_path, nant, nchan, d, flags)
    assert table.vis_cal == "DfLLS Jones" and table.term == "D"
    a1, a2 = np.triu_indices(nant, 1)
    nrow = len(a1)
    data = (rng.standard_normal((nrow, nchan, 4))
            + 1j * rng.standard_normal((nrow, nchan, 4))).astype(np.complex64)  # fmt: skip
    flag = np.zeros(data.shape, bool)
    flag[0, 0, 1] = True  # one flagged correlation flags the cell's four
    time = np.full(nrow, 100.0)
    rust, rf = cal_apply.apply(
        data, flag, time, a1, a2, freq, [table], interp="nearest"
    )
    py, pf = caltable.correct(data, flag, time, a1, a2, freq, [table],
                              time_interp="nearest")  # fmt: skip
    assert np.array_equal(rf, pf)
    assert rf[0, 0].all() and not rf[0, 1].any()
    bad = (a1 == 2) | (a2 == 2)
    assert rf[bad].all() and not rf[~bad][1:].any()
    live = ~rf
    assert np.abs(rust - py)[live].max() < 1e-5
    v = data.astype(complex).reshape(nrow, nchan, 2, 2)
    ip, iq = np.linalg.inv(_jones(d[a1])), np.linalg.inv(_jones(d[a2]))
    want = (ip @ v @ np.conj(np.swapaxes(iq, -1, -2))).reshape(nrow, nchan, 4)
    assert np.abs(rust - want)[live].max() < 1e-5
    back, _ = cal_apply.apply(rust, flag, time, a1, a2, freq, [table],
                              interp="nearest", direction="corrupt")  # fmt: skip
    assert np.abs(back - data)[live].max() < 1e-5


def test_xfparang_table_keeps_q_u(tmp_path):
    from test_w2_commands import NANT, NCHAN

    table, _ = _dflls_table(tmp_path, NANT, NCHAN, np.zeros((NANT, NCHAN, 2)))
    x = caltable.from_gains(
        "Xfparang", [100.0], list(range(NANT)),
        np.full((1, NANT, NCHAN, 1), np.exp(0.4j)), subtables=table.subtables,
    )  # fmt: skip
    x.keywords["QU"] = {"QU": np.array([[0.04], [0.09]])}
    caltable.write(x, tmp_path / "x.Xfparang")
    back = caltable.read(tmp_path / "x.Xfparang")
    assert back.kind == "Xfparang" and back.term == "X"
    assert np.allclose(np.asarray(back.keywords["QU"]["QU"]).reshape(-1), [0.04, 0.09])
    assert cal_apply.KINDS["Xfparang"] == cal_apply.KINDS["Xf"]


STRATEGY = {
    "version": 1,
    "fields": {"fcal": ["CAL"], "xcal": ["TGT"]},
    "calibrate": {
        "refant": "m000",
        "model": {"source": "unity"},
        "primary": {"terms": [{"type": "K"}, {"type": "G", "preapply": ["K"]}]},
        "polcal": {
            "model": {"source": "nrao", "name": "3C286"},
            "terms": [
                {"type": "Gpol", "solint": "60s", "preapply": ["K", "G"]},
                {"type": "KCROSS", "name": "Kc", "preapply": ["K", "G", "Gpol"]},
                {"type": "Xf", "name": "Xfp", "poltype": "Xfparang+QU",
                 "combine": "scan", "preapply": ["K", "G", "Gpol", "Kc"]},
                {"type": "Df", "name": "Dl", "poltype": "Dflls", "reference": "none",
                 "qu_from": "Xfp", "combine": "scan",
                 "preapply": ["K", "G", "Gpol", "Kc", "Xfp"]},
            ],
        },
    },
}  # fmt: skip


def _problems(raw):
    config, errors = core_config.resolve(raw)
    assert errors == [], errors
    return {r.path for r in core_config.refusals(config, ("calibrate",))}


def test_the_strategy_configures_and_its_errors_name_the_key(tmp_path):
    from test_c6w_polwire import _with_feed
    from test_w2_commands import make_ms

    if not core_ms_write.has_creator():
        pytest.skip("extension built without the table writer")
    assert _problems(STRATEGY) == set()
    config = core_config.validate(STRATEGY, ["calibrate"])
    ms = _with_feed(make_ms(tmp_path / "x.ms"))
    info = core_pipeline.inspect_ms(ms)
    terms = core_pipeline.chain_terms(config, info, tmp_path / "c.yaml")
    pol = {t["name"]: t for t in terms if t.get("type") in ("Xf", "Df")}
    assert pol["Xfp"]["poltype"] == "Xfparang+QU"
    assert pol["Dl"]["poltype"] == "Dflls" and pol["Dl"]["reference"] == "none"
    assert pol["Dl"]["model"] == "qu" and pol["Dl"]["qu_from"] == "Xfp"
    assert pol["Dl"]["fields"] == [1]  # on the polarised calibrator
    raw = copy.deepcopy(STRATEGY)
    terms = raw["calibrate"]["polcal"]["terms"]
    terms[2]["poltype"] = "Dflls"
    terms[3]["poltype"] = "Xfparang+QU"
    got = _problems(raw)
    assert {"calibrate.polcal.terms[2].poltype",
            "calibrate.polcal.terms[3].poltype",
            "calibrate.polcal.terms[3].reference"} <= got  # fmt: skip


def test_qu_from_must_name_an_xfparang_term(tmp_path):
    from test_c6w_polwire import _with_feed
    from test_w2_commands import make_ms

    if not core_ms_write.has_creator():
        pytest.skip("extension built without the table writer")
    raw = copy.deepcopy(STRATEGY)
    raw["calibrate"]["polcal"]["terms"][3]["qu_from"] = "Kc"
    config = core_config.validate(raw, ["calibrate"])
    ms = _with_feed(make_ms(tmp_path / "x.ms"))
    info = core_pipeline.inspect_ms(ms)
    with pytest.raises(core_pipeline.Refused, match="qu_from"):
        core_pipeline.chain_terms(config, info, tmp_path / "c.yaml")


def test_xf_branch_reaches_the_solve(tmp_path):
    """Issue #527's `branch` key is passed on to the Xf solve's spec."""
    from test_c6w_polwire import _with_feed
    from test_w2_commands import make_ms

    if not core_ms_write.has_creator():
        pytest.skip("extension built without the table writer")
    raw = copy.deepcopy(STRATEGY)
    terms = raw["calibrate"]["polcal"]["terms"]
    del terms[2]["poltype"]
    terms[2]["branch"] = "continuous"
    del terms[3]
    config = core_config.validate(raw, ["calibrate"])
    ms = _with_feed(make_ms(tmp_path / "x.ms"))
    info = core_pipeline.inspect_ms(ms)
    specs = core_pipeline.chain_terms(config, info, tmp_path / "c.yaml")
    xf = next(t for t in specs if t.get("name") == "Xfp")
    assert xf["branch"] == "continuous" and "poltype" not in xf


def test_polfromgain_fit_recovers_q_u_from_the_gain_ratio():
    # CASA's model: |gx/gy|^2 = r2 (1 + 2 q cos 2a + 2 u sin 2a), linear in
    # the parameters, so the fit returns them exactly.
    angle = np.linspace(-0.8, 0.6, 20)
    q, u, r2 = 0.04, -0.07, 1.21
    ratio2 = r2 * (1 + 2 * q * np.cos(2 * angle) + 2 * u * np.sin(2 * angle))
    gy = np.full(20, 0.9 + 0.1j)
    gx = gy * np.sqrt(ratio2)
    flag = np.zeros(20, bool)
    flag[3] = True
    gx[3] = 50.0  # a flagged sample does not enter the fit
    fit = cal_pol.polfromgain_fit(gx, gy, flag, angle, np.radians(30))
    assert fit.ok and fit.nsamp == 19
    assert fit.q == pytest.approx(q, abs=1e-12)
    assert fit.u == pytest.approx(u, abs=1e-12)
    assert fit.r2 == pytest.approx(r2, rel=1e-12)


def test_polfromgain_fit_leaves_out_what_casa_leaves_out():
    g = np.ones(10, complex)
    angle = np.linspace(0.0, 1.0, 10)
    few = np.ones(10, bool)
    few[:2] = False
    assert (
        cal_pol.polfromgain_fit(g, g, few, angle, 0.1).reason == "fewer than 3 samples"
    )
    narrow = cal_pol.polfromgain_fit(g, g, np.zeros(10, bool), angle, np.radians(60))
    assert not narrow.ok and narrow.reason == "parallactic coverage"


def test_polfromgain_angle_is_lifted_above_the_cycle():
    # An antenna at latitude -30 deg and a source at dec +30 deg: latitude
    # below declination, so negative angles are lifted by 2 pi (CASA).
    lat, lon = np.radians(-30.7), np.radians(21.4)
    r = 6378137.0
    xyz = (
        r * np.cos(lat) * np.cos(lon),
        r * np.cos(lat) * np.sin(lon),
        r * np.sin(lat),
    )
    t0 = 60540.8 * 86400.0
    pa = cal_pol.polfromgain_angle(t0 + np.arange(0, 6 * 3600, 600.0), 3.54, 0.53, xyz)
    assert np.all(pa >= 0.0)
    assert np.all(np.abs(np.diff(pa)) < 0.5)  # continuous through +-180
