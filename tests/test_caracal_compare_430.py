# SPDX-License-Identifier: MIT
"""caracal-compare-430 (research/caracal-compare-430.md): the flag copy tool, the CARACal
configuration writer and the tolerance reader. The MS round trip needs python-casacore
and is skipped without it."""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parents[1] / "research/results/caracal-compare-430"


def _load(name):
    spec = importlib.util.spec_from_file_location(f"cc430_{name}", HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


fc = _load("flagcopy")
bounds = _load("bounds")
kconfig = _load("kconfig")


# --- flagcopy, pure parts ---------------------------------------------------------------


def test_match_rows_finds_each_key_and_marks_missing():
    times = np.array([10, 20, 30])
    src = fc.pack_keys([0, 0, 1], [10, 20, 30], [0, 1, 0], [1, 2, 1], times)
    dst = fc.pack_keys(
        [1, 0, 0, 0], [30, 10, 20, 20], [0, 0, 1, 0], [1, 1, 2, 2], times
    )
    assert fc.match_rows(src, dst).tolist() == [2, 0, 1, -1]


def test_match_rows_refuses_duplicates():
    times = np.array([10])
    k = fc.pack_keys([0, 0], [10, 10], [0, 0], [1, 1], times)
    with pytest.raises(ValueError, match="duplicate"):
        fc.match_rows(k, k)


def test_chan_factor_equal_and_finer_grids():
    fs = np.array([100.0, 104.0])
    assert fc.chan_factor(fs, np.array([4.0, 4.0]), fs) == 1
    fd = np.array([98.5, 99.5, 100.5, 101.5, 102.5, 103.5, 104.5, 105.5])
    assert fc.chan_factor(fs, np.array([4.0, 4.0]), fd) == 4
    with pytest.raises(ValueError, match="line up"):
        fc.chan_factor(fs, np.array([4.0, 4.0]), fd + 1.0)
    with pytest.raises(ValueError, match="multiple"):
        fc.chan_factor(fs, np.array([4.0, 4.0]), fd[:5])


def test_expand_repeats_channels():
    f = np.array([[[True, False], [False, True]]])
    e = fc.expand(f, 2)
    assert e.shape == (1, 4, 2)
    assert e[0, :, 0].tolist() == [True, True, False, False]


# --- flagcopy, MS round trip ------------------------------------------------------------


def _make_ms(path, fields, ants, times, freqs, rng, flag_p=0.3):
    pt = pytest.importorskip("casacore.tables")
    desc = pt.complete_ms_desc("MAIN")
    t = pt.default_ms(str(path), desc)
    rows = [(f, tm, a, b) for tm in times for f in range(len(fields))
            for a in range(len(ants)) for b in range(a + 1, len(ants))]  # fmt: skip
    rng.shuffle(rows)
    n = len(rows)
    t.addrows(n)
    t.putcol("FIELD_ID", np.array([r[0] for r in rows], np.int32))
    t.putcol("TIME", np.array([r[1] for r in rows], float))
    t.putcol("ANTENNA1", np.array([r[2] for r in rows], np.int32))
    t.putcol("ANTENNA2", np.array([r[3] for r in rows], np.int32))
    t.putcol("FLAG", rng.random((n, len(freqs), 2)) < flag_p)
    t.putcol("FLAG_ROW", np.zeros(n, bool))
    t.close()
    for sub, col, vals in (("FIELD", "NAME", fields), ("ANTENNA", "NAME", ants)):
        s = pt.table(f"{path}/{sub}", readonly=False, ack=False)
        s.addrows(len(vals))
        s.putcol(col, vals)
        s.close()
    s = pt.table(f"{path}/SPECTRAL_WINDOW", readonly=False, ack=False)
    s.addrows(1)
    s.putcell("NUM_CHAN", 0, len(freqs))
    s.putcell("CHAN_FREQ", 0, np.asarray(freqs, float))
    s.putcell("CHAN_WIDTH", 0, np.full(len(freqs), freqs[1] - freqs[0], float))
    s.close()
    return n


def test_copy_round_trip_through_a_renumbering_split(tmp_path):
    pytest.importorskip("casacore.tables")
    from casacore import tables as pt

    rng = np.random.default_rng(430)
    times = [5e9 + 8.0 * i for i in range(4)]
    # SRC: a split with only the target (field 0) and antennas in another order, 2 channels.
    _make_ms(
        tmp_path / "src.ms", ["T"], ["m002", "m000", "m001"], times, [100.0, 104.0], rng
    )
    # DST: three fields, target is field 2, 8 channels (4x finer).
    fd = [98.5, 99.5, 100.5, 101.5, 102.5, 103.5, 104.5, 105.5]
    _make_ms(
        tmp_path / "dst.ms", ["C1", "C2", "T"], ["m000", "m001", "m002"], times, fd, rng
    )
    before = pt.table(str(tmp_path / "dst.ms"), ack=False).getcol("FLAG")
    res = fc.copy(
        tmp_path / "src.ms", tmp_path / "dst.ms", tmp_path / "out.json", "--fields", "T"
    )
    assert res["verified"] and res["chan_factor"] == 4 and res["unmatched_flagged"] == 0
    assert json.loads((tmp_path / "out.json").read_text())["dst_rows"] == 4 * 3
    d = pt.table(str(tmp_path / "dst.ms"), ack=False)
    after, fid = d.getcol("FLAG"), d.getcol("FIELD_ID")
    d.close()
    assert np.array_equal(after[fid != 2], before[fid != 2])  # other fields untouched
    # One row by hand: SRC antenna indices are permuted (m002, m000, m001).
    s = pt.table(str(tmp_path / "src.ms"), ack=False)
    st, sa, sb, sf = (s.getcol(c) for c in ("TIME", "ANTENNA1", "ANTENNA2", "FLAG"))
    s.close()
    d = pt.table(str(tmp_path / "dst.ms"), ack=False)
    dt, da, db = (d.getcol(c) for c in ("TIME", "ANTENNA1", "ANTENNA2"))
    d.close()
    names_s, names_d = ["m002", "m000", "m001"], ["m000", "m001", "m002"]
    j = int(np.flatnonzero(fid == 2)[0])
    pair = {names_d[da[j]], names_d[db[j]]}
    i = next(
        k
        for k in range(len(st))
        if st[k] == dt[j] and {names_s[sa[k]], names_s[sb[k]]} == pair
    )
    assert np.array_equal(after[j], np.repeat(sf[i], 4, axis=0))


def test_copy_refuses_unmatched_rows(tmp_path):
    pytest.importorskip("casacore.tables")
    rng = np.random.default_rng(1)
    _make_ms(tmp_path / "src.ms", ["T"], ["a", "b"], [1.0], [1.0, 2.0], rng)
    _make_ms(tmp_path / "dst.ms", ["T"], ["a", "b"], [1.0, 9.0], [1.0, 2.0], rng)
    with pytest.raises(SystemExit, match="no SRC row"):
        fc.copy(tmp_path / "src.ms", tmp_path / "dst.ms", tmp_path / "o.json")
    res = fc.copy(
        tmp_path / "src.ms",
        tmp_path / "dst.ms",
        tmp_path / "o.json",
        "--unmatched",
        "flag",
    )
    assert res["unmatched_flagged"] == 1 and res["verified"]


# --- kconfig ----------------------------------------------------------------------------


SHIPPED = """
general: {prefix: mypipelinerun}
getdata: {dataid: [''], extension: ms}
obsconf: {refant: '0'}
transform__2:
  enable: true
  split_field: {enable: true, otfcal: {enable: true, label_cal: '1gc1'}}
flag__2:
  enable: true
  flag_spw: {enable: true}
selfcal: {enable: true, img_npix: 4096, img_cell: 1.3, cal_timeslots_chunk: 240}
"""


def test_kconfig_applies_row_deviations_and_records_them(tmp_path):
    yaml = pytest.importorskip("yaml")
    shipped = tmp_path / "defaults.yml"
    shipped.write_text(SHIPPED)
    rows = json.loads((HERE / "rows.json").read_text())
    out = kconfig.write(shipped, rows["R1"], tmp_path / "run.yml", dataid="D")
    cfg = yaml.safe_load((tmp_path / "run.yml").read_text())
    assert cfg["selfcal"]["img_cell"] == 2.0
    assert cfg["flag__2"]["flag_spw"]["enable"] is False
    assert cfg["transform__2"]["split_field"]["chan_avg"] == 4
    assert cfg["getdata"]["dataid"] == ["D"]
    assert cfg["obsconf"]["target"] == ["ILTJ153010"]
    diff = (tmp_path / "run.yml.diff").read_text()
    assert "img_cell" in diff and out["changed"] >= 4


# --- bounds -----------------------------------------------------------------------------


def test_bounds_take_the_k_q_difference_with_the_floor_as_minimum():
    kq = {
        "q1_f": 1.0004,
        "q2": 1.03,
        "flux_m1": 0.999,
        "flux_bdsf": 1.0015,
        "imgdiff": 0.05,
    }
    b = bounds.freeze_from(kq, bounds.FLOOR)
    assert b["q2"] == pytest.approx(0.03)
    assert b["q1_f"] == pytest.approx(bounds.FLOOR["q1_f"])  # floor wins
    assert b["imgdiff"] == pytest.approx(bounds.FLOOR["imgdiff"])
    r_good = {
        "q1_f": 1.0005,
        "q2": 0.98,
        "flux_m1": 1.001,
        "flux_bdsf": 0.999,
        "imgdiff": 0.09,
    }
    assert bounds.read_against(r_good, b)["comparable"]
    r_bad = dict(r_good, imgdiff=0.3)
    v = bounds.read_against(r_bad, b)
    assert not v["comparable"] and v["missed"] == ["imgdiff"]


def test_model_flux_is_floor_bound_and_not_gated_against_k():
    kq = {"q1_f": 1.0, "q2": 1.0, "flux_m1": 0.80, "flux_bdsf": 1.0, "imgdiff": 0.05}
    b = bounds.freeze_from(kq, bounds.FLOOR)
    assert b["flux_m1"] == pytest.approx(bounds.FLOOR["flux_m1"])
    r = {"q1_f": 1.0, "q2": 1.0, "flux_m1": 1.2, "flux_bdsf": 1.0, "imgdiff": 0.05}
    assert bounds.read_against(r, b, "K")["comparable"]
    assert bounds.read_against(r, b, "Q")["missed"] == ["flux_m1"]


# --- plant.py (amendment 7) -----------------------------------------------------------

plant = _load("plant")


def test_plant_sum_matches_the_catalog_predictor():
    from snel.core_catalog import point_catalog_predict

    rng = np.random.default_rng(1)
    uvw = rng.uniform(-8000, 8000, (50, 3))
    freq = np.linspace(5.4e8, 1.09e9, 16)
    pos = {"sources": [{"ra": 232.2, "dec": 28.4}, {"ra": 233.0, "dec": 29.6}]}
    flux = np.array([0.002, 0.016])
    ra0, dec0 = np.radians(plant.CENTRE)
    got = plant._plant(uvw, freq, plant._lmn(pos, ra0, dec0), flux)
    radec = np.radians([[p["ra"], p["dec"]] for p in pos["sources"]])
    want = point_catalog_predict(
        uvw, radec, (ra0, dec0), freq, flux, np.zeros((2, 0)), np.full(2, 1e9)
    )
    assert np.allclose(got, want, rtol=0, atol=1e-9)


def test_plant_positions_are_reproducible_and_frozen(tmp_path):
    cat = HERE / "R0/post/cat-K.json"
    plant.positions(cat, tmp_path / "p.json")
    got = json.loads((tmp_path / "p.json").read_text())["sources"]
    frozen = json.loads((HERE / "R0s/plant-positions.json").read_text())["sources"]
    # Whole-pixel offsets and fluxes exactly; sky positions to 1e-9 deg (the trig of
    # astropy's WCS and libm differ in the last bits between Windows and Linux).
    key = ("id", "dx", "dy", "flux_jy")
    assert [[p[k] for k in key] for p in got] == [[p[k] for k in key] for p in frozen]
    for a, b in zip(got, frozen):
        assert abs(a["ra"] - b["ra"]) < 1e-9 and abs(a["dec"] - b["dec"]) < 1e-9
    assert sorted(p["flux_jy"] for p in got) == sorted(np.repeat(plant.LEVELS_JY, 8))


def test_plant_read_and_discriminate(tmp_path):
    rows = [{"flux_jy": 0.001, "aperture": 1.08}, {"flux_jy": 0.016, "aperture": 1.0}]
    m = {"matched": 39, "median": {"bdsf": 1.01, "aperture": 1.01}, "rows": rows}
    (tmp_path / "d.json").write_text(json.dumps(m))
    plant.read(tmp_path / "d.json", tmp_path / "r.json")
    assert json.loads((tmp_path / "r.json").read_text())["recovers"]
    s = dict(m, rows=[dict(r, aperture=1.0) for r in rows])
    (tmp_path / "s.json").write_text(json.dumps(s))
    plant.discriminate(tmp_path / "d.json", tmp_path / "s.json", tmp_path / "x.json")
    assert json.loads((tmp_path / "x.json").read_text())["discriminates"]
