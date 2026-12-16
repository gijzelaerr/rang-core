# SPDX-License-Identifier: MIT
"""Issue #566: `applycal` caches compact/packed calibration tables per
`(table, spw, table_field)` across chunks (including constant per-antenna `B`
weight scales for single-slot bandpass tables and pre-packed `G`/`T` terms in
`_weight_scale`), and `apply_complex` defers new-column initialisation (`#85`)
and skips chunks with no selected rows when the output column already exists.
All outputs are bit-for-bit byte-identical."""

import hashlib
import json
import shutil

import numpy as np
import pytest
from rang import applycal, cal_apply, core_ms, core_ms_write, core_tasks
from rang import core_writeback as wb
from rang.formats import caltable
from test_c4b_applycal import NANT, NCHAN, NROW, column, make_ms
from test_w2_commands import cli, write_config
from test_w2_commands import make_ms as w2_make_ms

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def _sha(ms, name):
    with core_ms.open_table(ms) as t:
        return hashlib.sha256(
            np.ascontiguousarray(t.getcol(name)).tobytes()
        ).hexdigest()


def _pre_566_weight_scale(kind, table, interp, spw, table_field, chunk, freqs, nant):
    """Pre-#566 `_weight_scale`: uncached `_b_scale` for B and uncached
    `cal_apply.apply(..., direction='corrupt')` for G/T."""
    a1, a2, time = chunk["ANTENNA1"], chunk["ANTENNA2"], chunk["TIME"]
    if kind == "B":
        uniq, inv = np.unique(time, return_inverse=True)
        s = applycal._b_scale(table, interp, spw, table_field, nant, uniq)
        sp, sq = s[a1, inv.reshape(-1)], s[a2, inv.reshape(-1)]
        out = np.stack(
            [
                sp[:, 0] * sq[:, 0],
                sp[:, 0] * sq[:, 1],
                sp[:, 1] * sq[:, 0],
                sp[:, 1] * sq[:, 1],
            ],
            axis=-1,
        )
        return out[:, None, :].astype(np.float32)
    if len(table.solution_frequencies(spw)) == 1:
        freqs = freqs[:1]
    ones = np.ones((len(time), len(freqs), 4), np.complex64)
    g, _ = cal_apply.apply(
        ones,
        False,
        time,
        a1,
        a2,
        freqs,
        [table],
        spw=spw,
        interp=[interp],
        direction="corrupt",
        nant=nant,
        table_fields=[table_field],
    )
    return (np.abs(g.astype(np.complex128)) ** 2).astype(np.float32)


def _make_tables(ms, *, b_slots=1, g_multi_chan=False):
    rng = np.random.default_rng(56_601 + 10 * b_slots + int(g_multi_chan))
    with core_ms.open_table(ms) as t:
        times = np.unique(t.getcol("TIME"))
    sub_1 = caltable.subtables_from_ms(ms, single_channel=True)
    sub_n = caltable.subtables_from_ms(ms, single_channel=False)

    k_vals = rng.uniform(-1.5, 1.5, (2, NANT, 1, 2)).astype(np.float32)
    k_tab = caltable.from_gains(
        "K",
        [float(times[1]), float(times[-2])],
        list(range(NANT)),
        k_vals,
        subtables=sub_1,
        field_id=0,
    )

    g_nchan = NCHAN if g_multi_chan else 1
    g_sub = sub_n if g_multi_chan else sub_1
    g_vals = (
        (0.85 + 0.35 * rng.random((3, NANT, g_nchan, 2)))
        * np.exp(1j * rng.uniform(-1.2, 1.2, (3, NANT, g_nchan, 2)))
    ).astype(np.complex64)
    g_flg = rng.random((3, NANT, g_nchan, 2)) < 0.12
    g_tab = caltable.from_gains(
        "G",
        [float(times[0]), float(times[len(times) // 2]), float(times[-1])],
        list(range(NANT)),
        g_vals,
        g_flg,
        subtables=g_sub,
        field_id=0,
    )

    t_vals = (
        (0.9 + 0.25 * rng.random((2, NANT, 1, 1)))
        * np.exp(1j * rng.uniform(-0.8, 0.8, (2, NANT, 1, 1)))
    ).astype(np.complex64)
    t_flg = np.zeros((2, NANT, 1, 1), bool)
    t_flg[0, 1, 0, 0] = True
    t_tab = caltable.from_gains(
        "T",
        [float(times[2]), float(times[-3])],
        list(range(NANT)),
        t_vals,
        t_flg,
        subtables=sub_1,
        field_id=0,
    )

    b_times = (
        [float(times.mean())]
        if b_slots == 1
        else [float(times[1]), float(times[len(times) // 2]), float(times[-2])]
    )
    b_vals = (
        (0.8 + 0.4 * rng.random((len(b_times), NANT, NCHAN, 2)))
        * np.exp(1j * rng.uniform(-1.0, 1.0, (len(b_times), NANT, NCHAN, 2)))
    ).astype(np.complex64)
    b_flg = rng.random((len(b_times), NANT, NCHAN, 2)) < 0.15
    # Include an antenna whose B channels are all flagged (scale must fall back to 1).
    b_flg[:, 3, :, 1] = True
    b_tab = caltable.from_gains(
        "B",
        b_times,
        list(range(NANT)),
        b_vals,
        b_flg,
        subtables=sub_n,
        field_id=0,
    )
    return k_tab, g_tab, t_tab, b_tab


@pytest.mark.parametrize("b_slots", [1, 3])
@pytest.mark.parametrize("g_multi_chan", [False, True])
@pytest.mark.parametrize("interp", ["linear", "nearest", "linearvalid", "nearestvalid"])
def test_compact_tables_and_weight_scale_are_bit_identical_and_cached(
    tmp_path, monkeypatch, b_slots, g_multi_chan, interp
):
    base = make_ms(tmp_path / "base.ms")
    rng = np.random.default_rng(56_610)
    with wb.WriteBack(base) as session:
        session.ensure_column("WEIGHT_SPECTRUM")
        session.write(
            "WEIGHT_SPECTRUM",
            0,
            rng.uniform(2.0, 6.0, (NROW, NCHAN, 4)).astype(np.float32),
        )
        session.ensure_column("SIGMA_SPECTRUM")
        session.write(
            "SIGMA_SPECTRUM",
            0,
            rng.uniform(0.4, 1.8, (NROW, NCHAN, 4)).astype(np.float32),
        )
    k_tab, g_tab, t_tab, b_tab = _make_tables(
        base, b_slots=b_slots, g_multi_chan=g_multi_chan
    )
    tables = [k_tab, g_tab, t_tab, b_tab]
    freqs = applycal.ms_info(base)["chan_freq"][0]

    # 1. Direct `_weight_scale` bit-identity against pre-#566 on all rows.
    with core_ms.open_table(base) as tb:
        chunk = {k: tb.getcol(k) for k in ("TIME", "ANTENNA1", "ANTENNA2")}
    for tab in (g_tab, t_tab, b_tab):
        ct = applycal._CompactTable.from_table(tab, 0, cal_apply.POOLED)
        got_ct = applycal._weight_scale(
            tab.kind, ct, interp, 0, cal_apply.POOLED, chunk, freqs, NANT
        )
        got_raw = applycal._weight_scale(
            tab.kind, tab, interp, 0, cal_apply.POOLED, chunk, freqs, NANT
        )
        want = _pre_566_weight_scale(
            tab.kind, tab, interp, 0, cal_apply.POOLED, chunk, freqs, NANT
        )
        assert got_ct.shape == want.shape
        assert got_ct.tobytes() == want.tobytes(), (tab.kind, b_slots, interp)
        assert got_raw.tobytes() == want.tobytes(), (tab.kind, b_slots, interp)

    # 2. Full chunked `applycal` (`chunk_rows=7` -> 18 chunks) vs single-chunk
    # (`chunk_rows=NROW`) and pack-call count check.
    ms_chunked = shutil.copytree(base, tmp_path / "chunked.ms")
    ms_whole = shutil.copytree(base, tmp_path / "whole.ms")

    pack_calls = 0
    orig_pack = cal_apply.pack

    def counting_pack(*args, **kwargs):
        nonlocal pack_calls
        pack_calls += 1
        return orig_pack(*args, **kwargs)

    monkeypatch.setattr(cal_apply, "pack", counting_pack)

    s_chunked = applycal.applycal(
        ms_chunked,
        tables,
        interp=[interp],
        gainfield=[""],
        calwt=[True],
        chunk_rows=7,
        executor=core_tasks.Executor(overlap=True),
    )
    # 1 multi-term `packed_terms` pack + 2 single-term packs (`G` and `T`; `K`
    # is unweighted and `B` uses `b_weight_scale`) across all 18 chunks!
    assert pack_calls == 3

    s_whole = applycal.applycal(
        ms_whole,
        tables,
        interp=[interp],
        gainfield=[""],
        calwt=[True],
        chunk_rows=NROW,
        executor=core_tasks.Executor(overlap=False),
    )
    s_chunked.pop("ms"), s_whole.pop("ms")
    assert s_chunked == s_whole
    for col in ("CORRECTED_DATA", "FLAG", "WEIGHT", "WEIGHT_SPECTRUM", "SIGMA"):
        assert _sha(ms_chunked, col) == _sha(ms_whole, col), col


def test_apply_complex_skips_unselected_chunks_and_matches_prefilled_bytes(tmp_path):
    """`apply_complex` on an MS where only field 0 (`CAL`, rows 0..119) was
    solved (`primary` `complex` term), leaving field 1 (`TGT`, rows 120..239)
    unselected:
    1. On a fresh `CORRECTED_DATA` column, `init='deferred'` writes every chunk
       of `CORRECTED_DATA` once (no double-write on selected chunks, no `FLAG`
       writes on unselected chunks) and matches a pre-filled MS bit for bit.
    2. On an existing `CORRECTED_DATA` column, unselected chunks perform zero
       writes to `CORRECTED_DATA` or `FLAG` and preserve pre-existing values."""
    ms_cal = w2_make_ms(tmp_path / "cal.ms")
    cfg = write_config(tmp_path)
    cli("calibrate", str(cfg), str(ms_cal))
    cal_summary = json.loads(
        (ms_cal.with_name("cal.ms.rang-run") / "calibrate" / "summary.json").read_text(
            "utf-8"
        )
    )
    tbl = cal_summary["tables"][0]
    store = tbl["store"]
    term_name = tbl["name"]

    # Reference arm: pre-fill CORRECTED_DATA from DATA upfront, then run with
    # one whole-MS chunk.
    ms_ref = shutil.copytree(ms_cal, tmp_path / "ref.ms")
    wb.add_imaging_columns(ms_ref, columns=("CORRECTED_DATA",))
    sum_ref = applycal.apply_complex(ms_ref, store, term_name, (4, 8), chunk_rows=1000)

    # Arm 1: fresh column (`CORRECTED_DATA` absent), `chunk_rows=20` (6 chunks
    # on CAL rows 0..119, 6 unselected chunks on TGT rows 120..239).
    ms_fresh = shutil.copytree(ms_cal, tmp_path / "fresh.ms")
    fresh_writes = []
    with wb.WriteBack(
        ms_fresh,
        stage="apply",
        chunk_rows=20,
        on_chunk=lambda ev, col, s, n: (
            fresh_writes.append((col, s, n)) if ev == "written" else None
        ),
    ) as session:
        sum_fresh = applycal.apply_complex(
            ms_fresh, store, term_name, (4, 8), chunk_rows=20, session=session
        )

    assert sum_fresh["column_added"] is True
    assert sum_ref["column_added"] is False
    assert wb.read_journal(ms_fresh)["initialising"] == []
    for key in (
        "term",
        "fields",
        "partitions",
        "cells_flagged_before",
        "cells_flagged_after",
    ):
        assert sum_fresh[key] == sum_ref[key], key
    for col in ("CORRECTED_DATA", "FLAG", "FLAG_ROW", "DATA", "WEIGHT"):
        assert _sha(ms_fresh, col) == _sha(ms_ref, col), col

    # Every chunk of the fresh column was written once (12 chunks, not 12 + 6),
    # and FLAG was written only on the 6 selected chunks (start < 120).
    corr_starts = [s for col, s, _ in fresh_writes if col == "CORRECTED_DATA"]
    flag_starts = [s for col, s, _ in fresh_writes if col == "FLAG"]
    assert corr_starts == list(range(0, 240, 20))
    assert flag_starts == list(range(0, 120, 20))

    # Arm 2: existing `CORRECTED_DATA` with distinct sentinel values on TGT
    # rows (115..239), including a partially-selected boundary chunk (`chunk_rows=25`
    # -> chunk `100..125` has 20 CAL rows and 5 TGT rows; chunks `125..240` have
    # zero selected rows and must not be written at all).
    ms_exist = shutil.copytree(ms_cal, tmp_path / "exist.ms")
    wb.add_imaging_columns(ms_exist, columns=("CORRECTED_DATA",))
    with core_ms.open_table(ms_exist) as t:
        shape = t.getcol("DATA").shape
    sentinel = (
        (np.arange(np.prod(shape), dtype=np.float32).reshape(shape) + 7.0)
        * (1.0 - 0.5j)
    ).astype(np.complex64)
    with core_ms_write.open_table(ms_exist, readonly=False) as t:
        t.putcol("CORRECTED_DATA", sentinel)

    exist_writes = []
    with wb.WriteBack(
        ms_exist,
        stage="apply",
        chunk_rows=25,
        on_chunk=lambda ev, col, s, n: (
            exist_writes.append((col, s, n)) if ev == "written" else None
        ),
    ) as session:
        sum_exist = applycal.apply_complex(
            ms_exist, store, term_name, (4, 8), chunk_rows=25, session=session
        )

    assert sum_exist["column_added"] is False
    # Chunks starting at >= 125 have zero selected rows: zero writes!
    assert [s for col, s, _ in exist_writes if col == "CORRECTED_DATA"] == [
        0,
        25,
        50,
        75,
        100,
    ]
    assert [s for col, s, _ in exist_writes if col == "FLAG"] == [0, 25, 50, 75, 100]
    got_corr = column(ms_exist, "CORRECTED_DATA")
    ref_corr = column(ms_ref, "CORRECTED_DATA")
    assert got_corr[:120].tobytes() == ref_corr[:120].tobytes()
    assert got_corr[120:].tobytes() == sentinel[120:].tobytes()
    assert _sha(ms_exist, "FLAG") == _sha(ms_ref, "FLAG")

    # Arm 3: fresh column with partially-selected boundary chunk (`chunk_rows=25`).
    ms_partial = shutil.copytree(ms_cal, tmp_path / "partial.ms")
    applycal.apply_complex(ms_partial, store, term_name, (4, 8), chunk_rows=25)
    for col in ("CORRECTED_DATA", "FLAG"):
        assert _sha(ms_partial, col) == _sha(ms_ref, col), col
