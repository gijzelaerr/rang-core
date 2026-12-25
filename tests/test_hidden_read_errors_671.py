# SPDX-License-Identifier: MIT
"""Issue #671: read errors that passed as missing data in applycal, listobs
and report."""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest
from snel import applycal, core_ms, core_ms_write, listobs, report

_spec = importlib.util.spec_from_file_location(
    "c4b_applycal", Path(__file__).with_name("test_c4b_applycal.py")
)
c4b = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(c4b)


def _damage(monkeypatch, column, row):
    """Every read of `column` that includes `row` fails, as for a truncated
    file; the table still says that the cell is written."""
    getcol = core_ms.Table.getcol

    def read(self, name, startrow=0, nrow=None, chans=None):
        stop = self.nrows if nrow is None else startrow + nrow
        if name == column and startrow <= row < stop:
            raise OSError("short read of table.f0")
        return getcol(self, name, startrow, nrow, chans)

    monkeypatch.setattr(core_ms.Table, "getcol", read)


def _add_field(ms):
    """A third field whose PHASE_DIR is never written."""
    with core_ms_write.open_table(ms / "FIELD", readonly=False) as t:
        t.addrows(1)
        t.putcell("NAME", 2, "NOWHERE")


def test_nearest_needs_the_phase_centres(tmp_path, monkeypatch):
    ms = c4b.make_ms(tmp_path / "x.ms")
    table = c4b.two_field(ms)
    whole = applycal.ms_info(ms)
    assert applycal.field_map(table, "nearest", whole) == {0: 0, 1: 1}
    _add_field(ms)
    info = applycal.ms_info(ms)
    # An unwritten cell is that field's only; the others keep theirs.
    assert np.array_equal(info["phase_dir"][:2], whole["phase_dir"])
    assert np.isnan(info["phase_dir"][2]).all()
    with pytest.raises(applycal.ApplyError, match="no phase centre.*'NOWHERE'"):
        applycal.field_map(table, "nearest", info)
    assert applycal.field_map(table, "TGT", info) == {0: 1, 1: 1, 2: 1}
    # Only the fields that are corrected and have rows need one.
    assert applycal.field_map(table, "nearest", info, [1]) == {1: 1}
    (group,) = applycal.applycal(ms, [table], gainfield=["nearest"], field="TGT")[
        "tables"
    ]
    assert group["field_map"] == {"TGT": 1}
    _damage(monkeypatch, "PHASE_DIR", 1)
    with pytest.raises(OSError, match="PHASE_DIR at row 1: short read"):
        applycal.ms_info(ms)


def test_a_field_without_rows_needs_no_phase_centre(tmp_path):
    ms = c4b.make_ms(tmp_path / "x.ms")
    table = c4b.two_field(ms)
    _add_field(ms)

    def maps(**kwargs):
        out = applycal.applycal(ms, [table], gainfield=["nearest"], **kwargs)
        return out["tables"][0]["field_map"]

    assert maps() == {"CAL": 0, "TGT": 1}
    with core_ms_write.open_table(ms, readonly=False) as t:
        scan = np.asarray(t.getcol("SCAN_NUMBER"))
        field = np.asarray(t.getcol("FIELD_ID"))
        scan[:6], scan[6:], field[:6] = 2, 1, 2
        t.putcol("SCAN_NUMBER", scan)
        t.putcol("FIELD_ID", field)
    assert maps(scan=[1]) == {"CAL": 0, "TGT": 1}
    for selection in ({}, {"scan": [2]}, {"field": "NOWHERE"}):
        with pytest.raises(applycal.ApplyError, match="no phase centre.*'NOWHERE'"):
            maps(**selection)


def test_parallactic_angles_need_their_own_field_only(tmp_path):
    from snel import cal_pol

    spec = importlib.util.spec_from_file_location(
        "c6w", Path(__file__).with_name("test_c6w_polwire.py")
    )
    c6w = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(c6w)
    ms = c4b.make_ms(tmp_path / "x.ms")
    c6w._with_feed(ms)
    with core_ms.open_table(ms) as t:
        times = np.unique(t.getcol("TIME"))
    want = cal_pol.angle_table_at(ms, times, [0, 1], 1)[1]
    _add_field(ms)
    assert np.array_equal(cal_pol.angle_table_at(ms, times, [0, 1], 1)[1], want)


def test_listobs_stops_at_a_cell_it_cannot_read(tmp_path, monkeypatch):
    ms = c4b.make_ms(tmp_path / "x.ms")
    _add_field(ms)  # unwritten, and without rows: listed as before
    assert listobs.summary(ms)["nfields"] == 2
    _damage(monkeypatch, "PHASE_DIR", 1)
    with pytest.raises(OSError, match="PHASE_DIR at row 1: short read"):
        listobs.summary(ms)


def _run(path):
    """A run directory with a flag and a selfcal stage and their receipts."""
    stages = {s: {"status": "done"} for s in ("flag", "selfcal")}
    rounds = [{"round": 1, "term": {"type": "G"}, "solve": {}}]
    index = {"stages": {s: {"receipt": f"{s}.json"} for s in stages}}
    for name, record in {
        "state.json": {"stages": stages},
        "flag/summary.json": {"flagged_before": 0.1, "flagged_after": 0.2},
        "selfcal/summary.json": {"fields": [{"field": "TGT", "rounds": rounds}]},
        "receipts/index.json": index,
        "receipts/flag.json": {"timings": {"wall_seconds": 3.0}},
        "receipts/selfcal.json": {"timings": {"wall_seconds": 4.0}},
    }.items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_text(json.dumps(record), encoding="utf-8")
    return path


@pytest.mark.parametrize("damage", ['{"cut":', "[]", None])
@pytest.mark.parametrize(
    "name",
    [
        "flag/summary.json",
        "selfcal/summary.json",
        "receipts/index.json",
        "receipts/flag.json",
    ],
)
def test_report_names_what_it_cannot_read(tmp_path, capsys, name, damage):
    run = _run(tmp_path)
    assert report.main([str(run), "--no-ms"]) == 0
    whole = json.loads((run / "report" / "report.json").read_text(encoding="utf-8"))
    assert whole["unreadable"] == [] and capsys.readouterr().err == ""
    assert whole["selfcal"] and whole["flags"]["stages"]
    assert whole["stages"][0]["command_wall_seconds"] == 3.0
    assert "cannot be read" not in (run / "report" / "report.html").read_text()
    if damage is None:
        (run / name).unlink()
    else:
        (run / name).write_text(damage, encoding="utf-8")
    assert report.main([str(run), "--no-ms"]) == 0
    got = json.loads((run / "report" / "report.json").read_text(encoding="utf-8"))
    # A stage without a summary is ordinary; a receipt in the index is not.
    want = [] if damage is None and name != "receipts/flag.json" else [str(run / name)]
    assert [e["path"] for e in got["unreadable"]] == want
    err = capsys.readouterr().err
    page = (run / "report" / "report.html").read_text(encoding="utf-8")
    for path in want:
        assert path in err and "Files that cannot be read" in page


@pytest.mark.parametrize(
    "name, record, text",
    [
        ("state.json", {"stages": {"flag": None, "selfcal": {}}}, "stages.flag is"),
        (
            "state.json",
            {"stages": {"flag": {"summary": 42}, "selfcal": {}}},
            "flag.summary is",
        ),
        ("state.json", {"ms": 1, "stages": {"flag": {}, "selfcal": {}}}, "ms is not"),
        ("flag/summary.json", {"flagged_after": 0.2, "groups": [None]}, "groups[0] is"),
        ("flag/summary.json", {"flagged_after": 0.2, "groups": None}, "groups is not"),
        ("flag/summary.json", {"flagged_after": "x"}, "flagged_after is not a number"),
        ("selfcal/summary.json", {"fields": [None]}, "fields[0] is not"),
        ("selfcal/summary.json", {"fields": [{"rounds": [1]}]}, "rounds[0] is not"),
        ("receipts/flag.json", {"timings": []}, "timings is not"),
        ("receipts/index.json", {"stages": {"flag": {}}}, "names no receipt"),
        ("receipts/index.json", {"stages": {"flag": None}}, "names no receipt"),
        ("receipts/index.json", {"stages": []}, "stages is not"),
        ("receipts/flag.json", {"timings": [1]}, "timings is not"),
    ],
)
def test_report_survives_records_of_another_shape(tmp_path, name, record, text):
    run = _run(tmp_path)
    (run / name).write_text(json.dumps(record), encoding="utf-8")
    assert report.main([str(run), "--no-ms"]) == 0
    got = json.loads((run / "report" / "report.json").read_text(encoding="utf-8"))
    assert {e["path"] for e in got["unreadable"]} == {str(run / name)}
    assert any(text in e["error"] for e in got["unreadable"]), got["unreadable"]
    assert [s["stage"] for s in got["stages"]] == ["flag", "selfcal"]
