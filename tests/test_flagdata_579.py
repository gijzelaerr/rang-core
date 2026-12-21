# SPDX-License-Identifier: MIT
"""Issue #579: `snel.flagdata` raises `SelectionError` (not `KeyError`) on an
unknown `datacolumn`; `shadow_rows` is byte-identical to the pre-#579
algorithm where each TIME has one field, and on TIMEs shared by fields
follows CASA's FlagAgentShadow (one iterator buffer per field: only that
field's selected rows and its own direction)."""

import dataclasses
import importlib.util
import math
import shutil
from pathlib import Path

import numpy as np
import pytest
from snel import core_ms_write, core_writeback, flagdata, tasks

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "v8b_cases_579", ROOT / "tools" / "oracles" / "casa" / "v8b_cases.py"
)
cases = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cases)

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


@pytest.fixture(scope="module")
def edges_ms(tmp_path_factory):
    out = tmp_path_factory.mktemp("fd579") / "syn-edges.ms"
    cases.build_edges(out)
    return out


def _reference_shadow_rows(meta, rows, tolerance=0.0):
    """Exact pre-#579 `shadow_rows` algorithm (`np.flatnonzero(time == t)[0]`)
    used to verify 0-ULP byte-identity of the `order[bounds]` lookup."""
    m = meta.main
    out = np.zeros(meta.nrows, bool)
    time, field = m["TIME"], m["FIELD_ID"]
    a1, a2, uvw = m["ANTENNA1"], m["ANTENNA2"], np.asarray(m["UVW"], np.float64)
    nant = len(meta.ant_names)
    r = meta.ant_diam / 2.0
    pos = meta.ant_pos
    times = np.unique(time[rows])
    first_field = {}
    for t in times:
        first_field[t] = int(field[np.flatnonzero(time == t)[0]])
    src = {}
    for f in sorted(set(first_field.values())):
        ts = np.array([t for t in times if first_field[t] == f])
        for t, v in zip(ts, flagdata._source_itrs(ts, *meta.field_dir[f]), strict=True):
            src[t] = v
    iu, ju = np.triu_indices(nant, 1)
    limit = r[iu] + r[ju] - tolerance
    margin = np.inf
    order = np.argsort(time, kind="stable")
    bounds = np.searchsorted(time[order], times, side="left")
    ends = np.searchsorted(time[order], times, side="right")
    for t, lo, hi in zip(times, bounds, ends, strict=True):
        at = order[lo:hi]
        at = at[a1[at] != a2[at]]
        bvec = pos[iu] - pos[ju]
        wv = bvec @ src[t]
        dist = np.sqrt(np.maximum((bvec * bvec).sum(axis=1) - wv * wv, 0.0))
        key = {(int(a), int(b)): k for k, a, b in zip(at, a1[at], a2[at], strict=True)}
        for p, (i, j) in enumerate(zip(iu, ju, strict=True)):
            k = key.get((int(i), int(j)))
            sign = 1.0
            if k is None:
                k = key.get((int(j), int(i)))
                sign = -1.0
            if k is not None:
                dist[p] = math.hypot(uvw[k, 0], uvw[k, 1])
                wv[p] = sign * uvw[k, 2]
        margin = (
            min(margin, float(np.min(np.abs(dist - limit)))) if len(dist) else margin
        )
        hit = dist < limit
        dead = set(np.where(wv[hit] > 0, ju[hit], iu[hit]).tolist())
        if dead:
            mine = order[lo:hi]
            mine = mine[rows[mine]]
            sel = np.isin(a1[mine], list(dead)) | np.isin(a2[mine], list(dead))
            out[mine[sel]] = True
    return out, (None if math.isinf(margin) else margin)


@pytest.mark.parametrize("mode", ["clip", "tfcrop", "manual", "extend"])
def test_prepare_rejects_invalid_datacolumn_with_selection_error(edges_ms, mode):
    with pytest.raises(flagdata.SelectionError, match=r"datacolumn='BOGUS'"):
        flagdata.prepare(edges_ms, mode, {}, {"datacolumn": "BOGUS"})


def test_run_chunked_rejects_invalid_datacolumn_with_selection_error(
    edges_ms, tmp_path
):
    ms = tmp_path / "chunked.ms"
    shutil.copytree(edges_ms, ms)
    meta = flagdata.read_meta(ms)
    meta.nchan, meta.ncorr = core_writeback.layout(ms)["cell"]
    sel = flagdata.select(meta, "extend")
    res = flagdata.Result(mode="extend")
    with core_writeback.WriteBack(
        ms, flag_backup=core_writeback.DEFAULT_BACKUP, stage="test"
    ) as w:
        spans = list(w.chunks())
        with pytest.raises(flagdata.SelectionError, match=r"datacolumn='BOGUS'"):
            flagdata._run_chunked(
                w, meta, sel, "extend", {"datacolumn": "BOGUS"}, spans, res
            )


def test_tasks_flagdata_manual_invalid_datacolumn_raises_value_error(
    edges_ms, tmp_path
):
    ms = tmp_path / "manual_bad_dc.ms"
    shutil.copytree(edges_ms, ms)
    with pytest.raises(tasks.Unsupported, match=r"datacolumn='BOGUS'"):
        tasks.flagdata(
            ms, mode="manual", antenna="0", datacolumn="BOGUS", flagbackup=False
        )
    assert not list(tmp_path.glob("*.snel-receipt.json"))


def _synthetic_meta(shared):
    """Five TIMEs (unsorted), three fields; with `shared` the TIMEs repeat
    across fields, else each TIME has its own field."""
    rng = np.random.default_rng(579)
    nant = 5
    ant_names = [f"m{i:03d}" for i in range(nant)]
    ant_diam = np.full(nant, 13.5, np.float64)
    # Close ITRF positions near MeerKAT so missing-row geometry and shadowing trigger.
    base_itrf = np.array([5_109_360.0, 2_006_852.0, -3_238_948.0], np.float64)
    offsets = np.array(
        [
            [0.0, 0.0, 0.0],
            [8.0, 2.0, -3.0],
            [25.0, -10.0, 4.0],
            [-6.0, 4.0, 5.0],
            [50.0, 30.0, -12.0],
        ],
        np.float64,
    )
    ant_pos = base_itrf + offsets
    field_dir = np.array([[0.35, -0.52], [1.10, -0.45], [2.25, -0.60]], np.float64)
    if shared:
        t_pool = np.array(
            [5.1e9 + 30.0, 5.1e9 + 10.0, 5.1e9 + 20.0, 5.1e9 + 10.0, 5.1e9 + 30.0]
        )
    else:
        t_pool = 5.1e9 + np.array([50.0, 10.0, 30.0, 20.0, 40.0])
    rows_time, rows_field, rows_a1, rows_a2, rows_uvw = [], [], [], [], []
    for idx, t in enumerate(t_pool):
        f = idx % 3
        for a1 in range(nant):
            for a2 in range(a1 + 1, nant):
                if (a1 + a2 + idx) % 3 == 0:
                    continue  # Omit baseline row so ITRS field projection is exercised.
                rows_time.append(t)
                rows_field.append(f)
                rows_a1.append(a1)
                rows_a2.append(a2)
                rows_uvw.append(rng.normal(scale=12.0, size=3))
    return flagdata.Meta(
        path=Path("synthetic.ms"),
        main={
            "TIME": np.asarray(rows_time, np.float64),
            "FIELD_ID": np.asarray(rows_field, np.int32),
            "ANTENNA1": np.asarray(rows_a1, np.int32),
            "ANTENNA2": np.asarray(rows_a2, np.int32),
            "UVW": np.asarray(rows_uvw, np.float64),
        },
        ant_names=ant_names,
        ant_pos=ant_pos,
        ant_diam=ant_diam,
        field_names=["F0", "F1", "F2"],
        field_dir=field_dir,
        spw_freq=[np.array([1.284e9])],
        spw_width=[np.array([8.5e5])],
        spw_names=["spw0"],
        dd_spw=np.array([0], np.int32),
        dd_pol=np.array([0], np.int32),
        pol_corr=[np.array([9, 10, 11, 12], np.int32)],
        processor_type=["CORRELATOR"],
    )


def test_shadow_rows_matches_reference_where_each_time_has_one_field():
    meta = _synthetic_meta(shared=False)
    nrows = meta.nrows
    for sel_mask in (
        np.ones(nrows, bool),
        meta.main["FIELD_ID"] == 1,
        meta.main["FIELD_ID"] == 2,
        np.zeros(nrows, bool),
    ):
        expected, expected_margin = _reference_shadow_rows(
            meta, sel_mask, tolerance=1.5
        )
        meta.extra.clear()
        got = flagdata.shadow_rows(meta, sel_mask, tolerance=1.5)
        assert expected.any() or not sel_mask.any()
        assert np.array_equal(got, expected)
        assert meta.extra["shadow_margin_m"] == expected_margin


def _only(meta, keep):
    main = {k: v[keep] for k, v in meta.main.items()}
    return dataclasses.replace(meta, main=main, extra={})


def test_shadow_rows_on_shared_times_uses_each_fields_own_rows():
    # CASA's flagdata iterator puts each FIELD_ID in its own buffer, so a
    # field's shadow flags depend on its own selected rows and direction only.
    meta = _synthetic_meta(shared=True)
    field = meta.main["FIELD_ID"]
    union = np.zeros(meta.nrows, bool)
    for f in range(3):
        keep = field == f
        got = flagdata.shadow_rows(meta, keep, tolerance=1.5)
        alone = flagdata.shadow_rows(_only(meta, keep), np.ones(keep.sum(), bool), 1.5)
        assert not got[~keep].any()
        assert np.array_equal(got[keep], alone)
        union |= got
    assert union.any()
    assert np.array_equal(
        flagdata.shadow_rows(meta, np.ones(meta.nrows, bool), 1.5), union
    )
