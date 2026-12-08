# SPDX-License-Identifier: MIT
"""Issues #74 and #75 (research/cal-select.md): a calibrate term's `scan`
and `timerange` select the rows it solves on with CASA's (casacore's
MSSelection) semantics; without them the configuration, its stage hash and
the solves are as before. Xf at `solint: inf` combines scans unless
`combine` is given; KCROSS stays per scan. On a field with two scans whose cross-hand delay
differs, KCROSS per scan gives two delays, combined one, and a scan or
timerange selection the delay of the scan it keeps."""

import copy
import datetime

import numpy as np
import pytest
from rang import (
    cal_chain,
    cal_fluxscale,
    cal_pol,
    cal_select,
    core_config,
    core_ms,
    core_ms_write,
)
from rang import core_writeback as wb

# -- scan ------------------------------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason="clean-room rewrite (research/cal-select.md section 7, S6): '&' between scan "
    "clauses is in neither casacore note 263 section 9 nor casadocs; refused, open for the "
    "coordinator",
)
def test_scan_forms_are_casacores():
    got = cal_select.parse_scan("17,21~23, >30, <=2, >=5&<=7, >10&<13, <4, >=40")
    assert got == ((17, 17), (21, 23), (31, None), (None, 2), (5, 7), (11, 12),
                   (None, 3), (40, None))  # fmt: skip
    numbers = np.arange(50)
    assert list(np.flatnonzero(cal_select.scan_mask("17,21~23", numbers))) == [
        17, 21, 22, 23,
    ]  # fmt: skip
    assert list(np.flatnonzero(cal_select.scan_mask(">47", numbers))) == [48, 49]
    assert list(np.flatnonzero(cal_select.scan_mask("<2", numbers))) == [0, 1]


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param(
            "21~21",
            marks=pytest.mark.xfail(
                strict=True,
                reason="clean-room rewrite (research/cal-select.md section 7, S3): note 263 "
                "appendix A names only N0 > N1 an illegal range, so N~N is accepted",
            ),
        ),
        "23~21",
        "a",
        "1-3",
        "",
        "1,,2",
        ">=5&<=5",
    ],
)
def test_scan_forms_outside_the_grammar_are_errors(bad):
    with pytest.raises(ValueError, match="scan"):
        cal_select.parse_scan(bad)


def test_scan_values_from_yaml():
    assert cal_select.scan_text(21) == "21"
    assert cal_select.scan_text([17, 21]) == "17,21"
    assert cal_select.scan_text("17,21~23") == "17,21~23"
    assert cal_select.scan_text(None) is None and cal_select.scan_text("") is None
    for bad in (True, [], [1.5], [-1], {"a": 1}):
        with pytest.raises((TypeError, ValueError)):
            cal_select.scan_text(bad)


# -- timerange -------------------------------------------------------------------------

MJD0 = datetime.datetime(1858, 11, 17)


def _mjds(text):
    """MJD seconds of an ISO time."""
    return (datetime.datetime.fromisoformat(text) - MJD0).total_seconds()


@pytest.mark.xfail(
    strict=True,
    reason="clean-room rewrite (research/cal-select.md section 7, T8, T9): note 263 section "
    "2.1 says '>T0' 'Selects all times greater than T0' and a single T0 selects rows "
    "'within an integration time of T0'; the rewrite takes > and < strict and the full "
    "EXPOSURE, the test the bound included and half the EXPOSURE",
)
def test_timerange_forms_are_casacores():
    first = _mjds("2026-03-01T19:00:00")
    times = first + np.arange(0, 4 * 3600 + 1, 600.0)  # every 10 min for 4 h

    def keep(text, exposure=8.0):
        hit = cal_select.time_mask(text, times, first, exposure)
        return [round((t - first) / 60) for t in times[hit]]

    # A range includes both ends; a missing date is the first row's.
    assert keep("2026/03/01/20:10:00~20:40:00") == [70, 80, 90, 100]
    assert keep("20:10:00~20:40:00") == [70, 80, 90, 100]
    # T1 without a date takes T0's: here the next day's, so nothing.
    assert keep("2026/03/02/20:10:00~20:40:00") == []
    assert keep("20:10:00+00:30:00") == [70, 80, 90, 100]
    # > and < include the bound (casacore's selectTimeGT/LT).
    assert keep(">22:50:00") == [230, 240]
    assert keep("<19:10:00") == [0, 10]
    # One time: within half the first row's EXPOSURE.
    assert keep("19:30:04") == [30]
    assert keep("19:30:05") == []
    assert keep("19:30:05", exposure=10.0) == [30]
    # Clauses are a union.
    assert keep("19:00:00~19:10:00, >22:59:00") == [0, 10, 240]
    # Seconds cut to milliseconds as casacore's splitSec cuts them.
    assert keep("19:59:59.9999~20:00:00") == [60]
    with pytest.raises(ValueError, match="lower bound > upper bound"):
        keep("20:40:00~20:10:00")


@pytest.mark.parametrize(
    "bad",
    ["09:14", "2026/03/01", "*:00:00:00", "[20:00:00~21:00:00]", "20:00:00+5",
     "2026/13/01/00:00:00", "2026/02/30/00:00:00",
     pytest.param("1800/01/01/00:00:00", marks=pytest.mark.xfail(
         strict=True,
         reason="clean-room rewrite (research/cal-select.md section 7, T13): no document "
         "refuses dates before MJD 0; the rewrite accepts them")),
     "", "a"],
)  # fmt: skip
def test_timerange_forms_outside_the_subset_are_errors(bad):
    with pytest.raises(ValueError, match="timerange"):
        cal_select.parse_timerange(bad)


def test_minutes_seconds_is_named():
    with pytest.raises(ValueError, match="minutes and seconds"):
        cal_select.parse_timerange("09:14")


# -- configuration ---------------------------------------------------------------------

RAW = {
    "version": 1,
    "fields": {"fcal": ["CAL"], "xcal": ["TGT"]},
    "calibrate": {
        "refant": "m000",
        "model": {"source": "unity"},
        "primary": {
            "terms": [
                {"type": "K"},
                {"type": "G", "preapply": ["K"]},
                {"type": "B", "combine": "scan", "preapply": ["K", "G"]},
            ]
        },
    },
}
# `core_config.stage_hash(RAW, "calibrate")` on origin/main daa6b75f, before
# issues #74 and #75: the keys left out keep it.
HASH_BEFORE = "5b3d423820d1fab61a773d344361b6344abe13043df3083f9e1c9b91ca359f5b"
# The same with a polcal block whose KCROSS and Xf give combine: the hash
# of a configuration that writes combine out is kept too.
HASH_POL_BEFORE = "bc0ebca76b4a5a10c7c1832acf335ce3776e48497333c37b90c8e909d9368501"


def _resolve(raw):
    config, errors = core_config.resolve(raw)
    return config, errors


def test_without_the_keys_the_terms_and_the_hash_are_unchanged():
    config, errors = _resolve(RAW)
    assert errors == []
    for term in config["calibrate"]["primary"]["terms"]:
        assert "scan" not in term and "timerange" not in term
    assert core_config.stage_hash(config, "calibrate") == HASH_BEFORE
    # An empty selection is no selection.
    raw = copy.deepcopy(RAW)
    raw["calibrate"]["primary"]["terms"][0]["scan"] = ""
    raw["calibrate"]["primary"]["terms"][0]["timerange"] = ""
    config, errors = _resolve(raw)
    assert errors == [] and core_config.stage_hash(config, "calibrate") == HASH_BEFORE


def test_the_keys_are_read_and_checked():
    raw = copy.deepcopy(RAW)
    terms = raw["calibrate"]["primary"]["terms"]
    terms[0]["scan"] = [1, 3]
    terms[1]["scan"] = "1~3"
    terms[1]["timerange"] = "20:10:00~20:40:00"
    terms[2]["scan"] = 2
    config, errors = _resolve(raw)
    assert errors == []
    got = config["calibrate"]["primary"]["terms"]
    assert [t.get("scan") for t in got] == ["1,3", "1~3", "2"]
    assert got[1]["timerange"] == "20:10:00~20:40:00"
    assert core_config.stage_hash(config, "calibrate") != HASH_BEFORE
    terms[0]["scan"] = "3~1"
    terms[1]["timerange"] = "09:14"
    _, errors = _resolve(raw)
    paths = [p for p, _ in errors]
    assert "calibrate.primary.terms[0].scan" in paths
    assert "calibrate.primary.terms[1].timerange" in paths


def test_the_complex_term_refuses_them():
    raw = copy.deepcopy(RAW)
    raw["calibrate"]["refant"] = None
    raw["calibrate"]["primary"]["terms"] = [{"type": "complex", "scan": 3}]
    config, errors = _resolve(raw)
    assert errors == []
    paths = {r.path for r in core_config.refusals(config, ["calibrate"])}
    assert "calibrate.primary.terms[0].scan" in paths


def _pol(*terms):
    raw = copy.deepcopy(RAW)
    raw["calibrate"]["polcal"] = {
        "model": {"source": "nrao", "name": "3C286"},
        "terms": [{"type": "Gpol", "solint": "60s", "preapply": ["K", "G"]}]
        + [dict(t, preapply=["K", "G", "Gpol"]) for t in terms],
    }
    config, errors = _resolve(raw)
    assert errors == [], errors
    return {t["name"]: t for t in config["calibrate"]["polcal"]["terms"]}


def test_xf_at_solint_inf_combines_scans_by_default_and_kcross_does_not():
    got = _pol(
        {"type": "KCROSS", "name": "Kc"},
        {"type": "Xf", "name": "Xf"},
        {"type": "KCROSS", "name": "Kc0", "combine": ""},
        {"type": "Xf", "name": "Xf0", "combine": ""},
        {"type": "KCROSS", "name": "Kc60", "solint": "60s"},
        {"type": "Xf", "name": "Xfobs", "combine": "obs"},
        {"type": "Df", "name": "Df", "field": ["fcal"]},
    )
    assert got["Kc"]["combine"] == "" and got["Xf"]["combine"] == "scan"
    assert got["Kc0"]["combine"] == "" and got["Xf0"]["combine"] == ""
    assert got["Kc60"]["combine"] == "" and got["Xfobs"]["combine"] == "obs"
    assert got["Gpol"]["combine"] == "" and got["Df"]["combine"] == ""


def test_kcross_and_xf_with_combine_written_hash_as_before():
    raw = copy.deepcopy(RAW)
    raw["calibrate"]["polcal"] = {
        "model": {"source": "nrao", "name": "3C286"},
        "terms": [
            {"type": "Gpol", "solint": "60s", "preapply": ["K", "G"]},
            {
                "type": "KCROSS",
                "name": "Kc",
                "combine": "",
                "preapply": ["K", "G", "Gpol"],
            },
            {"type": "Xf", "combine": "scan", "preapply": ["K", "G", "Gpol", "Kc"]},
        ],
    }
    config, errors = _resolve(raw)
    assert errors == []
    assert core_config.stage_hash(config, "calibrate") == HASH_POL_BEFORE
    # As the gate configurations write them (KCROSS without combine, Xf
    # with combine: scan), and with Xf's combine left out: the same hash.
    del raw["calibrate"]["polcal"]["terms"][1]["combine"]
    config, _ = _resolve(raw)
    assert core_config.stage_hash(config, "calibrate") == HASH_POL_BEFORE
    del raw["calibrate"]["polcal"]["terms"][2]["combine"]
    config, _ = _resolve(raw)
    assert core_config.stage_hash(config, "calibrate") == HASH_POL_BEFORE
    # Xf with combine: '' written is per scan, as main resolved it without.
    raw["calibrate"]["polcal"]["terms"][2]["combine"] = ""
    config, _ = _resolve(raw)
    assert core_config.stage_hash(config, "calibrate") != HASH_POL_BEFORE


# -- the solves ------------------------------------------------------------------------

POL = (1.0, 0.05, 0.08, 0.0)
TAU_NS = {2: 10.0, 9: 40.0}  # the cross-hand delay put into each scan of field 1


@pytest.fixture(scope="module")
def two_scans(tmp_path_factory):
    """C2e's calibrator MS with C6w's FEED; field 1's last 10 of 20 times
    moved 3 h later as scan 9; MODEL_DATA the polarised point model, and
    field 1's DATA that model rotated by P with a different KCROSS delay on
    the cross hands in each scan."""
    pytest.importorskip("astropy")
    if not core_ms_write.has_creator():
        pytest.skip("extension built without the table writer")
    from test_c2e_calibrate import calibrator_ms
    from test_c6w_polwire import _with_feed

    ms = _with_feed(calibrator_ms(tmp_path_factory.mktemp("calsel") / "x.ms", seed=74))
    with core_ms.open_table(ms) as t:
        field = t.getcol("FIELD_ID")
        time = t.getcol("TIME")
        scan = t.getcol("SCAN_NUMBER")
        data = t.getcol("DATA")
        a1, a2 = t.getcol("ANTENNA1"), t.getcol("ANTENNA2")
    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as t:
        freq = np.asarray(t.getcol("CHAN_FREQ")[0], float)
    rows = np.flatnonzero(field == 1)
    late = rows[time[rows] >= np.unique(time[rows])[10]]
    time[late] += 3 * 3600.0
    scan[late] = 9
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("TIME", time)
        t.putcol("SCAN_NUMBER", scan)
    nchan = len(freq)
    model = np.array(cal_fluxscale.smodel_view(len(field), nchan, POL), np.complex64)
    w = wb.WriteBack(ms, stage="test")
    w.begin()
    try:
        w.ensure_column("MODEL_DATA", init=lambda start, n: model[start : start + n])
    finally:
        w.close()
    rotated = cal_pol.rotate(
        model[rows], *cal_pol.row_angles(ms, time[rows], a1[rows], a2[rows], 1)
    )
    v = np.array(rotated, np.complex64)
    tau = np.array([TAU_NS[s] for s in scan[rows]])[:, None] * 1e-9
    kc = np.exp(2j * np.pi * tau * (freq - freq.mean())[None, :])
    v[..., 1] *= kc
    v[..., 2] *= np.conj(kc)
    data[rows] = v
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("DATA", data)
    return ms


def _kcross(ms, tmp_path, budget=None, average_time=False, **select):
    term = {"type": "KCROSS", "name": "Kc", "fields": [1], "solint": "inf",
            "combine": "", "refant": None, "refantmode": "flex", "minsnr": 3.0,
            "minblperant": 4, "uvrange": "", "preapply": [], "interp": [],
            "model": "column", "model_column": "MODEL_DATA", "parang": True,
            "frame": "casa", "receptor_angle": None, "estimator": "refined"}  # fmt: skip
    term.update(select)
    out = cal_chain.run(
        ms, [term], out_dir=tmp_path / "out", weight_column="WEIGHT",
        budget=budget, average_time=average_time,
    )  # fmt: skip
    step = out["steps"][0]
    return (
        step,
        np.asarray(step["solutions"][0]["delay_ns"]),
        out["tables"]["Kc"]["table"],
    )


def _first_hms(ms, which):
    """hh:mm:ss of field 1's `which` integration (seconds of its day)."""
    with core_ms.open_table(ms) as t:
        time = t.getcol("TIME")[t.getcol("FIELD_ID") == 1]
    s = np.unique(time)[which] % 86400.0
    return f"{int(s // 3600):02d}:{int(s % 3600 // 60):02d}:{s % 60:06.3f}"


def test_kcross_per_scan_combined_and_selected(two_scans, tmp_path):
    ms = two_scans
    step, per_scan, _ = _kcross(ms, tmp_path / "a")
    assert len(per_scan) == 2
    assert np.allclose(per_scan, [TAU_NS[2], TAU_NS[9]], atol=0.05)
    step, combined, table = _kcross(ms, tmp_path / "b", combine="scan")
    assert len(combined) == 1 and TAU_NS[2] < combined[0] < TAU_NS[9]
    assert "scan" not in step and "timerange" not in step
    # A scan selection solves on that scan alone.
    step, got, table = _kcross(ms, tmp_path / "c", combine="scan", scan="9")
    assert step["scan"] == "9" and np.allclose(got, [TAU_NS[9]], atol=0.05)
    assert set(np.asarray(table.main["SCAN_NUMBER"]).tolist()) == {9}
    # So does a timerange over the first scan's times only.
    tr = f"{_first_hms(ms, 0)}~{_first_hms(ms, 9)}"
    step, got, _ = _kcross(ms, tmp_path / "d", combine="scan", timerange=tr)
    assert step["timerange"] == tr and np.allclose(got, [TAU_NS[2]], atol=0.05)
    # Within calibrate's own scan list; nothing left is an error.
    with pytest.raises(ValueError, match="selects no rows of field 1"):
        _kcross(ms, tmp_path / "e", scan="2", timerange=f">{_first_hms(ms, 19)}")


def test_selection_through_the_chunked_and_averaged_solve(
    two_scans, tmp_path, monkeypatch
):
    """Scans 2 and 9 from field 1's sixth time on (30 and 60 rows): two
    intervals, solved in chunks of one interval and averaged in time, give
    the whole solve's delays."""
    from types import SimpleNamespace

    from test_xf_avg_fix import cal_pol_budget

    select = {"scan": "2~9", "timerange": f">{_first_hms(two_scans, 5)}"}
    whole = _kcross(two_scans, tmp_path / "a", **select)[1]
    assert np.allclose(whole, [TAU_NS[2], TAU_NS[9]], atol=0.05)
    chunks = []
    real = cal_pol._each_chunk

    def spy(*args, **kwargs):
        for item in real(*args, **kwargs):
            chunks.append(1)
            yield item

    monkeypatch.setattr(cal_pol, "_each_chunk", spy)
    budget = SimpleNamespace(chain=lambda: cal_pol_budget(1000, nrows=60))
    got = _kcross(two_scans, tmp_path / "b", budget=budget, average_time=True,
                  **select)[1]  # fmt: skip
    assert len(chunks) > 1
    assert np.allclose(got, whole, atol=0.05)


def test_no_selection_passes_calibrates_scan_list_unchanged():
    term = {"type": "K"}
    assert cal_select.for_term(None, term) is None
    scans = [1, 2]
    assert cal_select.for_term(scans, term) is scans
    sel = cal_select.for_term(scans, {"scan": "2"})
    assert sel == cal_select.RowSelection((1, 2), "2", None)
    assert sel.setting() == {"within": [1, 2], "scan": "2"}


YAML = """\
version: 1
fields: {fcal: [CAL], xcal: [TGT]}
calibrate:
  refant: m000
  model: {source: unity}
  primary:
    terms:
      - {type: K, scan: "1"}
      - {type: G, preapply: [K], scan: "17,21~23", timerange: ">20:10:00"}
  polcal:
    model: {source: column, column: MODEL_DATA}
    terms:
      - {type: Gpol, solint: 60s, preapply: [K, G]}
      - type: KCROSS
        name: Kc
        preapply: [K, G, Gpol]
        scan: ">=2&<=9"
        timerange: "2017/06/20/12:00:00~2018/01/01/00:00:00"
"""


@pytest.mark.xfail(
    strict=True,
    reason="clean-room rewrite (research/cal-select.md section 7, S6): '&' between scan "
    "clauses is in neither casacore note 263 section 9 nor casadocs; refused, open for the "
    "coordinator",
)
def test_quoted_yaml_values_are_read_and_unquoted_ones_are_errors():
    raw = core_config.loads(YAML)
    config, errors = _resolve(raw)
    assert errors == []
    g = config["calibrate"]["primary"]["terms"][1]
    assert g["scan"] == "17,21~23" and g["timerange"] == ">20:10:00"
    bad = YAML.replace('timerange: ">20:10:00"', "timerange: 20:10:00")
    _, errors = _resolve(core_config.loads(bad))
    assert any(p.endswith("terms[1].timerange") and "quoted" in t for p, t in errors)
    bad = YAML.replace('scan: "17,21~23"', "scan: 17,21~23")
    _, errors = _resolve(core_config.loads(bad))
    assert any(p.endswith("terms[1].21~23") for p, _ in errors)


@pytest.mark.xfail(
    strict=True,
    reason="clean-room rewrite (research/cal-select.md section 7, S6): '&' between scan "
    "clauses is in neither casacore note 263 section 9 nor casadocs; refused, open for the "
    "coordinator",
)
def test_chain_terms_carry_the_selection(two_scans, tmp_path):
    from rang import core_pipeline

    config, errors = _resolve(core_config.loads(YAML))
    assert errors == []
    info = core_pipeline.inspect_ms(two_scans)
    terms = {t["name"]: t for t in core_pipeline.chain_terms(config, info, tmp_path)}
    assert (terms["K"]["scan"], "timerange" in terms["K"]) == ("1", False)
    assert terms["G"]["timerange"] == ">20:10:00"
    assert terms["Kc"]["scan"] == ">=2&<=9" and terms["Kc"]["combine"] == ""
    assert terms["Kc"]["timerange"].startswith("2017/")
    assert "scan" not in terms["Gpol"] and "timerange" not in terms["Gpol"]


def test_a_unit_model_solve_takes_the_selected_rows(two_scans):
    """G with CASA's unit model (`_solve_one`'s `_rows_of`) on field 1:
    per scan two solutions, on scan 9 one, from its rows only."""
    term = {"type": "G", "name": "G", "solint": "inf", "combine": "",
            "calmode": "ap", "refant": 0, "refantmode": "flex", "minsnr": 0.0,
            "minblperant": 2, "uvrange": "", "preapply": [], "interp": [],
            "max_iterations": 50, "stop_criterion": 1e-7, "stop_fraction": 0.99,
            "model": "unit"}  # fmt: skip
    common = {"model_column": "MODEL_DATA", "weight_column": "WEIGHT"}
    table = cal_chain._solve_one(two_scans, term, 1, {}, common)[0]
    assert sorted(set(np.asarray(table.main["SCAN_NUMBER"]).tolist())) == [2, 9]
    table = cal_chain._solve_one(two_scans, dict(term, scan="9"), 1, {}, common)[0]
    assert set(np.asarray(table.main["SCAN_NUMBER"]).tolist()) == {9}
    assert len(set(np.asarray(table.main["TIME"]).tolist())) == 1


# -- clean-room rules (research/cal-select.md section 7) --------------------------


def test_clean_room_rules_from_the_documents():
    first = _mjds("2026-03-01T19:00:00")
    times = first + np.arange(0, 4 * 3600 + 1, 600.0)

    def keep(text, exposure=8.0):
        hit = cal_select.time_mask(text, times, first, exposure)
        return [round((t - first) / 60) for t in times[hit]]

    # T8: > and < are strict (note 263 2.1 "greater than", "less than").
    assert keep(">22:50:00") == [240]
    assert keep("<19:10:00") == [0]
    # T9: a single time takes rows within one EXPOSURE.
    assert keep("19:30:07") == [30]
    assert keep("19:30:08") == []
    # T7: T0+dT includes both ends; T3: hours of 24 or more run on.
    assert keep("19:00:00+00:20:00") == [0, 10, 20]
    assert keep("24:00:00~30:00:00") == []
    assert keep("18:00:00~23:00:00") == list(range(0, 241, 10))
    # T6: a backwards range is an error, in the parse when it is known there.
    with pytest.raises(ValueError, match="ends before it starts"):
        cal_select.parse_timerange("20:40:00~20:10:00")
    # S3: N~N is a range of one scan; S4: < and > strict on scans.
    assert cal_select.parse_scan("21~21") == ((21, 21),)
    numbers = np.arange(10)
    assert list(np.flatnonzero(cal_select.scan_mask(">7, <1", numbers))) == [0, 8, 9]
    # G2: blanks anywhere have no effect.
    assert cal_select.parse_scan(" 1 ~ 3 ") == ((1, 3),)


def test_clean_room_single_time_reads_the_first_rows_exposure(two_scans):
    with core_ms.open_table(two_scans) as t:
        times = np.asarray(t.getcol("TIME"))
        exposure = float(np.asarray(t.getcol("EXPOSURE", 0, 1)).ravel()[0])
    stamp = datetime.timedelta(seconds=float(times[0])) + MJD0
    text = stamp.strftime("%Y/%m/%d/%H:%M:%S.%f")
    got = cal_select.RowSelection(None, None, text).keep(two_scans)
    assert got.any()
    assert np.all(np.abs(times[got] - times[0]) < exposure)
