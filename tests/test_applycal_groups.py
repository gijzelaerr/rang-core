# SPDX-License-Identifier: MIT
"""Issue #441: `applycal.applycal_groups` applies every target group in one
pass over the MS and writes the bytes, and returns the summaries, of one
`applycal` call per group in order: on a new and on an existing output
column, with calwt on one group only, with P, inline and in the process
pool."""

import shutil
from pathlib import Path

import pytest
from rang import applycal, cal_delay, cal_gain, core_ms, core_ms_write, core_tasks
from test_c2e_calibrate import calibrator_ms
from test_w3b_chainchunks import unit

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)

COLUMNS = ("FLAG", "CORRECTED_DATA", "WEIGHT", "WEIGHT_SPECTRUM")


@pytest.fixture(scope="module")
def cal(tmp_path_factory):
    root = tmp_path_factory.mktemp("groups441")
    pytest.importorskip("astropy")
    from test_c6w_polwire import _with_feed

    ms = _with_feed(calibrator_ms(root / "x.ms"))  # FEED for P
    k = cal_delay.gaincal(ms, field_id=0, refant=0, model=unit(ms, 0),
                          weight_column="WEIGHT")[0]  # fmt: skip
    g = cal_gain.gaincal(ms, field_id=0, refant=0, solint="int", gaintable=[k],
                         minblperant=3, model=unit(ms, 0),
                         weight_column="WEIGHT")[0]  # fmt: skip
    paths = {}
    for name, t in (("K", k), ("G", g)):
        applycal.caltable.write(t, root / name)
        paths[name] = str(root / name)
    return ms, paths


def _groups(paths):
    return [
        {"gaintable": [paths["K"], paths["G"]], "calwt": [False, True], "field": [0]},
        {"gaintable": [paths["K"]], "interp": ["nearest"], "field": [1]},
    ]


def _columns(ms):
    with core_ms.open_table(ms) as t:
        have = t.colnames()
        return {k: t.getcol(k).tobytes() for k in COLUMNS if k in have}


def _run(ms, paths, one_pass, processes, existing, **kw):
    if existing:  # a column an earlier apply left
        applycal.applycal(ms, [paths["G"]], field=[0, 1], chunk_rows=5)
    with core_tasks.executor({"data": {"processes": processes, "threads": 2}}) as ex:
        groups = _groups(paths)
        if one_pass:
            out = applycal.applycal_groups(ms, groups, chunk_rows=7, executor=ex, **kw)
        else:
            out = [
                applycal.applycal(ms, **g, chunk_rows=7, executor=ex, **kw)
                for g in groups
            ]
        tasks = ex.describe().get("tasks", {})
    return out, _columns(ms), tasks


@pytest.mark.parametrize(
    "processes, existing, parang",
    [(1, False, False), (1, True, False), (1, False, True), (2, False, True)],
)
def test_one_pass_equals_one_call_per_group(cal, tmp_path, processes, existing, parang):
    ms0, paths = cal
    kw = {"parang": True} if parang else {}
    arms = {}
    for one_pass in (False, True):
        ms = Path(shutil.copytree(ms0, tmp_path / f"{one_pass}" / "x.ms"))
        arms[one_pass] = _run(ms, paths, one_pass, processes, existing, **kw)
    (seq, seq_cols, seq_tasks), (one, one_cols, one_tasks) = arms[False], arms[True]
    for s in (*seq, *one):
        s.pop("ms")
    assert one == seq
    assert one_cols == seq_cols
    assert one[0]["column_added"] is not existing and not one[1]["column_added"]
    assert one[0]["rows"] and one[1]["rows"]
    if processes > 1:
        # one task per chunk for both groups, not one per chunk per group
        assert 0 < one_tasks["apply-casa"] == seq_tasks["apply-casa"] // 2


def test_groups_sharing_a_field_are_refused(cal, tmp_path):
    ms0, paths = cal
    ms = Path(shutil.copytree(ms0, tmp_path / "x.ms"))
    groups = _groups(paths)
    groups[1]["field"] = [0, 1]
    assert applycal.disjoint(ms, [[0], [1]])
    assert not applycal.disjoint(ms, [g["field"] for g in groups])
    with pytest.raises(applycal.ApplyError, match="share fields"):
        applycal.applycal_groups(ms, groups)
