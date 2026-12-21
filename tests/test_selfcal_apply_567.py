# SPDX-License-Identifier: MIT
"""Issue #567: `cal_selfcal.apply` uses `slice(None)` views when `len(sel) == n`,
skips copying `out[sel] = got` onto itself when `out is got`, and broadcasts 1-D
per-row bad-solution lookups across channels when `bad.shape[1] == 1`. All
written MS columns and returned summaries must equal the pre-#567 fancy-index
path bit for bit."""

import importlib.util
import shutil
from pathlib import Path

import numpy as np
import pytest
from snel import cal_apply, cal_selfcal, core_ms, core_ms_write
from snel import core_writeback as wb

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"tests/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


c5 = _load("test_c5_selfcal")

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def _col(ms, name):
    with core_ms.open_table(ms) as t:
        return t.getcol(name)


def _pre_567_apply(
    w,
    sol,
    *,
    input_column,
    output_column,
    chunk_rows=None,
    threads=0,
    copy_to=None,
    on_copied=None,
    write_output=True,
):
    """Verbatim pre-#567 `cal_selfcal.apply` as an explicit byte-identity oracle."""
    if copy_to is None and output_column == input_column:
        raise ValueError("the output column is the input column")
    if write_output:
        fresh = w.ensure_column(output_column, init="deferred")
    else:
        fresh = False
        w.ensure_column(output_column, init="data")
    if copy_to is not None:
        w.ensure_column(copy_to, init=None)
    nrows = w.layout["nrows"]
    row_bin = np.full(nrows, -1, np.int64)
    row_bin[sol.rows] = sol.time_bin
    gains = sol.gains_2x2()
    valid = sol.valid()
    fb = sol.freq_bin
    bad = None if write_output else cal_selfcal.bad_solutions(sol, threads)
    flagged_before = flagged_after = cells = 0
    for start, n in w.chunks(chunk_rows):
        rb = row_bin[start : start + n]
        sel = np.flatnonzero(rb >= 0)
        data = None
        if copy_to is not None:
            data = w.read(input_column, start, n)
            w.write(copy_to, start, np.asarray(data, np.complex64))
            if on_copied is not None:
                on_copied(start + n)
        if not len(sel):
            if fresh:
                w.write(
                    output_column,
                    start,
                    cal_selfcal._data_init(w, input_column, data, start, n),
                )
            continue
        if not write_output:
            flag = np.asarray(w.read("FLAG", start, n), bool)
            a1 = np.asarray(w.read("ANTENNA1", start, n), np.int64)[sel]
            a2 = np.asarray(w.read("ANTENNA2", start, n), np.int64)[sel]
            t = rb[sel]
            cell = (
                flag[sel].any(-1)
                | bad[t[:, None], fb[None, :], a1[:, None]]
                | bad[t[:, None], fb[None, :], a2[:, None]]
            )
            new = flag.copy()
            new[sel] = flag[sel] | cell[..., None]
            flagged_before += int(flag[sel].sum())
            flagged_after += int(new[sel].sum())
            cells += int(np.prod(new[sel].shape))
            w.write_flags(start, new)
            continue
        if data is None:
            data = w.read(input_column, start, n)
        flag = np.asarray(w.read("FLAG", start, n), bool)
        a1 = w.read("ANTENNA1", start, n)
        a2 = w.read("ANTENNA2", start, n)
        got, gflag = cal_apply.apply_jones(
            data[sel],
            flag[sel],
            a1[sel],
            a2[sel],
            gains,
            valid,
            rb[sel],
            fb,
            threads=threads,
        )
        if len(sel) == n:
            out = got
        elif output_column == input_column:
            out = np.array(data)
        elif fresh:
            out = cal_selfcal._data_init(w, input_column, data, start, n)
        else:
            out = np.array(w.read(output_column, start, n))
        out[sel] = got
        new = flag.copy()
        new[sel] = gflag | flag[sel]
        flagged_before += int(flag[sel].sum())
        flagged_after += int(new[sel].sum())
        cells += int(np.prod(got.shape))
        w.write(output_column, start, out)
        w.write_flags(start, new)
    if fresh:
        w.initialised(output_column)
    extra = {} if write_output else {"output_written": False}
    return {
        "input_column": input_column,
        "output_column": output_column,
        **extra,
        "rows": len(sol.rows),
        "cells": cells,
        "cells_flagged_before": flagged_before,
        "cells_flagged_after": flagged_after,
    }


def _spoil(sol):
    sol.flags[0, 0, 2] = True
    sol.gains[1, 0, 3] = 0.0
    sol.gains[2, 0, 4] = np.inf
    sol.gains[3, 0, 5, 1] = 0.0
    return sol


@pytest.mark.parametrize("write_output", [True, False])
@pytest.mark.parametrize("nfreq_mode", ["single", "multi"])
@pytest.mark.parametrize("selection", ["all", "subset_and_empty_chunks"])
@pytest.mark.parametrize("fused_copy", [False, True])
def test_selfcal_apply_matches_pre_567_bit_for_bit(
    tmp_path, write_output, nfreq_mode, selection, fused_copy
):
    base, _, _ = c5.make_ms(tmp_path / "base.ms", "pa", noise=0.05)
    with core_ms_write.open_table(base, readonly=False) as t:
        f = t.getcol("FLAG")
        f[::5, 1, 2] = True
        f[::9, :, 0] = True
        t.putcol("FLAG", f)

    nrows = len(_col(base, "TIME"))
    nchan = _col(base, "DATA").shape[1]
    if selection == "all":
        sel_rows = np.arange(nrows)
    else:
        # Leave leading chunk (0..16) and trailing chunk unselected, and make
        # middle chunks partially selected.
        keep = np.zeros(nrows, bool)
        keep[18 : nrows - 20] = True
        keep[25:30] = False
        sel_rows = np.flatnonzero(keep)

    term = {
        "name": "Sa",
        "type": "Sa",
        "solint": 2,
        **({} if nfreq_mode == "single" else {"freqint": max(1, nchan // 2)}),
    }
    sol = _spoil(
        cal_selfcal.solve(
            base,
            term,
            rows=sel_rows,
            field_id=0,
            input_column="DATA",
            model_column="MODEL_TRUE",
            weight_column="WEIGHT",
            refant=1,
        )
    )
    if nfreq_mode == "single":
        assert sol.gains.shape[1] == 1
    else:
        assert sol.gains.shape[1] > 1

    ms_got = shutil.copytree(base, tmp_path / "got.ms")
    ms_ref = shutil.copytree(base, tmp_path / "ref.ms")
    if fused_copy:
        for m in (ms_got, ms_ref):
            wb.add_imaging_columns(m, columns=("CORRECTED_DATA",))
        kw = {
            "input_column": "CORRECTED_DATA",
            "output_column": "CORRECTED_DATA",
            "copy_to": "CORRECTED_1GC",
            "write_output": write_output,
        }
    else:
        kw = {
            "input_column": "DATA",
            "output_column": "CORRECTED_DATA",
            "write_output": write_output,
        }

    copied_got, copied_ref = [], []
    with wb.WriteBack(ms_got, stage="selfcal", chunk_rows=17) as w_got:
        sum_got = cal_selfcal.apply(
            w_got, sol, chunk_rows=17, on_copied=copied_got.append, **kw
        )
    with wb.WriteBack(ms_ref, stage="selfcal", chunk_rows=17) as w_ref:
        sum_ref = _pre_567_apply(
            w_ref, sol, chunk_rows=17, on_copied=copied_ref.append, **kw
        )

    assert sum_got == sum_ref
    assert copied_got == copied_ref
    cols = ["CORRECTED_DATA", "FLAG", "FLAG_ROW", "DATA"]
    if fused_copy:
        cols.append("CORRECTED_1GC")
    for col in cols:
        assert _col(ms_got, col).tobytes() == _col(ms_ref, col).tobytes(), col


def test_full_chunk_passes_zero_copy_views_to_apply_jones(tmp_path, monkeypatch):
    """When every row in a chunk is selected (`len(sel) == n`), `data` and
    `flag` arrive at `cal_apply.apply_jones` without fancy-index copies and
    `w.write` receives the exact `got` buffer returned by `apply_jones`."""
    ms, _, _ = c5.make_ms(tmp_path / "view.ms", "pa", noise=0.05)
    nrows = len(_col(ms, "TIME"))
    sol = cal_selfcal.solve(
        ms,
        {"name": "Sa", "type": "Sa", "solint": 3},
        rows=np.arange(nrows),
        field_id=0,
        input_column="DATA",
        model_column="MODEL_TRUE",
        weight_column="WEIGHT",
        refant=1,
    )

    returned_outs = []
    written_outs = []
    orig_apply_jones = cal_apply.apply_jones

    def spy_apply_jones(data, flag, *args, **kwargs):
        got, gflag = orig_apply_jones(data, flag, *args, **kwargs)
        returned_outs.append(id(got))
        return got, gflag

    monkeypatch.setattr(cal_apply, "apply_jones", spy_apply_jones)
    with wb.WriteBack(ms, stage="selfcal", chunk_rows=20) as session:
        orig_write = session.write

        def spy_write(name, start, values):
            if name == "CORRECTED_DATA":
                written_outs.append(id(values))
            return orig_write(name, start, values)

        monkeypatch.setattr(session, "write", spy_write)
        cal_selfcal.apply(
            session,
            sol,
            input_column="DATA",
            output_column="CORRECTED_DATA",
            chunk_rows=20,
        )

    assert len(returned_outs) > 1
    assert returned_outs == written_outs
