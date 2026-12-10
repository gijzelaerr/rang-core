# SPDX-License-Identifier: MIT
"""Issue #92: Xf and Df flagged in the channels where a pre-applied B is
interpolated, not solved, and KCROSS fitted without them (`skip_filled_b`,
off by default)."""

import json
from types import SimpleNamespace

import numpy as np
import pytest
from rang import cal_bandpass, cal_chain, cal_pol, core_config
from rang.formats import caltable


def table(flags, kind="B"):
    flags = np.asarray(flags, bool)
    main = {
        "FLAG": [f for f in flags],
        "CPARAM": [np.ones(f.shape, np.complex64) for f in flags],
    }
    return caltable.CalTable(f"{kind} Jones", main, {}, {}, [])


def test_filled_channels_are_bridged_or_filled_ones():
    # rows (slot, antenna) x 6 channels x 2 receptors
    f = np.zeros((3, 6, 2), bool)
    f[0, 2, 0] = True  # bridged on one receptor of one antenna
    f[1, :, 1] = True  # a receptor flagged everywhere: not interpolated
    f[2, 5, :] = True  # an end channel: nearest, so interpolated too
    got = cal_bandpass.filled_channels(table(f))
    assert np.flatnonzero(got).tolist() == [2, 5]
    filled = np.zeros(6, bool)
    filled[3] = True
    got = cal_bandpass.filled_channels(table(f), filled)
    assert np.flatnonzero(got).tolist() == [2, 3, 5]


def test_flag_channels_keeps_values_and_counts():
    t = table(np.zeros((2, 4, 1), bool), "Xf")
    out, newly = cal_pol.flag_channels(t, np.array([0, 1, 0, 1], bool))
    assert newly == 4
    assert out.flags[:, [1, 3]].all() and not out.flags[:, [0, 2]].any()
    assert np.array_equal(out.params, t.params)
    with pytest.raises(ValueError, match="3 channels"):
        cal_pol.flag_channels(t, np.zeros(3, bool))


def test_skip_filled_b_off_is_the_table_as_given():
    xf = table(np.zeros((2, 4, 1), bool), "Xf")
    term = {"type": "Xf", "name": "Xf", "preapply": ["B"]}
    b = np.zeros((2, 4, 2), bool)
    b[0, 1, 0] = True
    tables = {"B": {"table": table(b), "type": "B"}}
    step = {}
    assert cal_chain._skip_filled_b(xf, term, tables, {}, step) is xf
    assert step == {}
    term["skip_filled_b"] = True
    out = cal_chain._skip_filled_b(
        xf, term, tables, {"B": np.eye(4, dtype=bool)[3]}, step
    )
    assert step["skip_filled_b"] == {
        "b_tables": ["B"], "channels": [1, 3], "newly_flagged": 4,
    }  # fmt: skip
    assert out.flags[:, [1, 3]].all() and not out.flags[:, [0, 2]].any()


def test_the_key_is_absent_unless_given():
    assert "skip_filled_b" in core_config.ABSENT_TERM_KEYS
    assert "skip_filled_b" in core_config.ALLOWED_TERM_KEYS["Xf"]
    assert "skip_filled_b" in core_config.ALLOWED_TERM_KEYS["Df"]
    assert "skip_filled_b" in core_config.ALLOWED_TERM_KEYS["KCROSS"]


def test_kcross_skip_off_is_the_term_as_given_on_adds_the_channels():
    b = np.zeros((2, 6, 2), bool)
    b[1, [0, 4], 1] = True
    tables = {"B": {"table": table(b), "type": "B"}, "G": {"type": "G"}}
    term = {"type": "KCROSS", "name": "Kcross", "preapply": ["G", "B"]}
    step = {}
    assert cal_chain._kcross_skip(term, tables, {}, step) is term
    assert step == {}
    term["skip_filled_b"] = True
    got = cal_chain._kcross_skip(term, tables, {}, step)
    assert got["skip_channels"] == [True, False, False, False, True, False]
    assert "skip_channels" not in term
    assert step["skip_filled_b"] == {"b_tables": ["B"], "channels": [0, 4]}
    # A worker gets the term through JSON (cal_chain.recipe): it survives.
    assert json.loads(json.dumps(got)) == got
    # No B pre-applied: nothing to skip, recorded as such.
    term2 = {**term, "preapply": ["G"]}
    step2 = {}
    assert cal_chain._kcross_skip(term2, tables, {}, step2) is term2
    assert step2["skip_filled_b"] == {"b_tables": [], "channels": []}


def test_write_filled_beside_the_table(tmp_path):
    b = np.zeros((1, 5, 2), bool)
    b[0, 2, 0] = True
    path = cal_chain._write_filled(tmp_path, "B", table(b), np.eye(5, dtype=bool)[4])
    assert path == tmp_path / "B.filled.json"
    doc = json.loads(path.read_text())
    assert doc["table"] == "B" and doc["nchan"] == 5
    assert doc["channels"] == [2, 4]


def _kcross_ld(
    nchan=128, tau_ns=2.5, bad=range(88, 128), bad_tau_ns=3.1, bad_phase=0.5
):
    """Loaded-like arrays: a polarised model and cross hands with delay
    `tau_ns`, except channels `bad`, which follow `bad_tau_ns` and a phase
    offset (a gap-filled B at the band edge)."""
    nant = 5
    a1, a2 = np.triu_indices(nant)
    nrow = a1.size
    freq = 856e6 + 856e6 * (np.arange(nchan) + 0.5) / nchan
    nu = freq - freq.mean()
    tau = np.full(nchan, tau_ns)
    off = np.zeros(nchan)
    tau[list(bad)] = bad_tau_ns
    off[list(bad)] = bad_phase
    g = np.exp(1j * (2 * np.pi * tau * 1e-9 * nu + off))
    u = (0.5 + 0.1 * (np.arange(nrow) % 7))[:, None]
    model = np.ones((nrow, nchan, 4), np.complex64)
    model[:, :, 1] = u
    model[:, :, 2] = u
    data = model.copy()
    data[:, :, 1] = u * g
    data[:, :, 2] = u * np.conj(g)
    return SimpleNamespace(
        keys=[0],
        data=data,
        model=model,
        weights=np.ones((nrow, nchan, 4), np.float32),
        flag=np.zeros((nrow, nchan, 4), bool),
        flag_row=np.zeros(nrow, bool),
        cols={"ANTENNA1": a1, "ANTENNA2": a2},
        time_bin=np.zeros(nrow, np.uint32),
        freq=freq,
        settings={},
    )


def test_kcross_solve_skips_the_channels():
    ld = _kcross_ld()
    pulled = cal_pol.kcross_solve(ld).delay_ns[0]
    assert abs(pulled - 2.5) > 0.2
    skip = np.zeros(128, bool)
    skip[88:] = True
    sol = cal_pol.kcross_solve(ld, skip)
    assert abs(sol.delay_ns[0] - 2.5) < 0.02
    assert np.all(sol.spectrum[0, skip] == 0)
    # The same as flagging those channels in the data.
    ld.flag[:, skip, :] = True
    flagged = cal_pol.kcross_solve(ld)
    assert flagged.delay_ns[0] == sol.delay_ns[0]
    assert np.array_equal(flagged.spectrum, sol.spectrum)
    # None: the solve as before, bit for bit.
    ld.flag[:] = False
    assert cal_pol.kcross_solve(ld, None).delay_ns[0] == pulled
    with pytest.raises(ValueError, match="3 channels"):
        cal_pol.kcross_solve(ld, np.zeros(3, bool))


def _chain_terms(skip):
    from test_c2e_calibrate import reference_terms

    k, g, b = reference_terms()[:3]
    kc = {**k, "type": "KCROSS", "name": "Kcross", "fields": [1], "parang": True,
          "estimator": "casa", "preapply": ["K", "G", "B"], "interp": []}  # fmt: skip
    kc.pop("refantmode")
    if skip:
        kc["skip_filled_b"] = True
    return [k, g, b, kc]


def test_the_chain_writes_the_mask_only_when_on_and_kcross_fits_without_it(
    tmp_path, monkeypatch
):
    """Through `cal_chain.run`: off, no mask file and no record; on, B's
    `B.filled.json` beside its table, KCROSS's step lists the channels, and
    its delay is the one `cal_pol.kcross` gives with those channels left
    out (the fixture's B has no gap, so the mask is forced here)."""
    pytest.importorskip("astropy")
    from rang import core_ms_write
    from test_c2e_calibrate import calibrator_ms
    from test_c6w_polwire import _with_feed

    if not core_ms_write.has_creator():
        pytest.skip("extension built without the table writer")
    ms = _with_feed(calibrator_ms(tmp_path / "c.ms", seed=34))
    off = cal_chain.run(ms, _chain_terms(False), out_dir=tmp_path / "off",
                        weight_column="WEIGHT")  # fmt: skip
    assert not list((tmp_path / "off").glob("*.filled.json"))
    assert all(
        "skip_filled_b" not in s and "filled_mask" not in s for s in off["steps"]
    )
    nchan = off["tables"]["B"]["table"].flags.shape[1]
    forced = np.zeros(nchan, bool)
    forced[: nchan // 4] = True
    real = cal_bandpass.filled_channels
    monkeypatch.setattr(
        cal_bandpass, "filled_channels", lambda t, f=None: real(t, f) | forced
    )
    on = cal_chain.run(ms, _chain_terms(True), out_dir=tmp_path / "on",
                       weight_column="WEIGHT")  # fmt: skip
    doc = json.loads((tmp_path / "on" / "B.filled.json").read_text())
    want = np.flatnonzero(real(on["tables"]["B"]["table"]) | forced).tolist()
    assert doc["channels"] == want
    step = on["steps"][3]
    assert step["skip_filled_b"] == {"b_tables": ["B"], "channels": want}
    for n in ("K", "G", "B"):
        assert (
            on["steps"][[s["name"] for s in on["steps"]].index(n)]["table_sha256"]
            == off["steps"][[s["name"] for s in off["steps"]].index(n)]["table_sha256"]
        )
    common = {"model_column": "MODEL_DATA", "weight_column": "WEIGHT"}
    kc = _chain_terms(True)[3]
    mask = [c in want for c in range(nchan)]
    _, rec = cal_chain._solve_pol(
        ms, {**kc, "skip_channels": mask}, 1, on["tables"], common
    )
    assert step["solutions"][0]["delay_ns"] == rec["delay_ns"]
    _, rec_off = cal_chain._solve_pol(ms, kc, 1, on["tables"], common)
    assert off["steps"][3]["solutions"][0]["delay_ns"] == rec_off["delay_ns"]
    assert rec["delay_ns"] != rec_off["delay_ns"]
