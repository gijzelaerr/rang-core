# SPDX-License-Identifier: MIT
"""0-ULP byte-identity and cache-invalidation tests for `cal_gain.solint_bins`,
`formats.caltable.{read,from_gains,CalTable}`, and `applycal._correct`."""

import importlib.util
import math
import pickle
from pathlib import Path

import numpy as np
import pytest
from snel import applycal, cal_apply, cal_gain, core_ms, core_ms_write
from snel.formats import caltable

ROOT = Path(__file__).resolve().parents[1]
_w1_spec = importlib.util.spec_from_file_location(
    "w1_for_b37_speed", ROOT / "examples" / "w1_writeback.py"
)
w1 = importlib.util.module_from_spec(_w1_spec)
_w1_spec.loader.exec_module(w1)


def _solint_bins_spec(time, scan, field_id, solint="inf", combine=""):
    """Independent pure-Python specification of `solint_bins` from its docstring."""
    comb = {c.strip() for c in str(combine).lower().split(",") if c.strip()}
    width = cal_gain.parse_solint(solint)
    t_list = [float(x) for x in time]
    s_list = [0 if "scan" in comb else int(x) for x in scan]
    f_list = [int(x) for x in field_id]
    n = len(t_list)
    if n == 0:
        return np.zeros(0, dtype=np.int64), []
    sorted_groups = sorted(set(zip(f_list, s_list)))
    g_index = {gk: idx for idx, gk in enumerate(sorted_groups)}
    row_g = [g_index[(f, s)] for f, s in zip(f_list, s_list)]
    by_g = {
        g: [t_list[i] for i in range(n) if row_g[i] == g]
        for g in range(len(sorted_groups))
    }
    row_slot = [0] * n
    if width == "int":
        t_map = {
            g: {tv: idx for idx, tv in enumerate(sorted(set(ts)))}
            for g, ts in by_g.items()
        }
        for i in range(n):
            row_slot[i] = t_map[row_g[i]][t_list[i]]
    elif width != "inf":
        t_min = {g: min(ts) for g, ts in by_g.items()}
        for i in range(n):
            row_slot[i] = math.floor((t_list[i] - t_min[row_g[i]]) / width)
    sorted_keys = sorted(set(zip(row_g, row_slot)))
    first_t = {
        k: min(t_list[i] for i in range(n) if (row_g[i], row_slot[i]) == k)
        for k in sorted_keys
    }
    ordered_keys = sorted(sorted_keys, key=lambda k: first_t[k])
    rank_of = {k: r for r, k in enumerate(ordered_keys)}
    bins = np.array(
        [rank_of[(row_g[i], row_slot[i])] for i in range(n)], dtype=np.int64
    )
    return bins, ordered_keys


@pytest.mark.parametrize("solint", ["inf", "int", "8s", "20s", 13.5])
@pytest.mark.parametrize("combine", ["", "scan"])
def test_solint_bins_matches_specification_across_layouts(solint, combine):
    rng = np.random.default_rng(20261217)

    # 1. Empty and single-row inputs
    for n in (0, 1):
        t = np.full(n, 5.0e9)
        s = np.ones(n, dtype=np.int32)
        f = np.zeros(n, dtype=np.int32)
        tb, keys = cal_gain.solint_bins(t, s, f, solint=solint, combine=combine)
        want_tb, want_keys = _solint_bins_spec(t, s, f, solint=solint, combine=combine)
        assert tb.dtype == np.int64
        assert np.array_equal(tb, want_tb)
        assert keys == want_keys

    # 2. Monotonic single-group with time gaps
    t_mono = np.repeat(np.array([0.0, 8.0, 16.0, 56.0, 64.0, 120.0]), 7)
    s_mono = np.full(len(t_mono), 3, dtype=np.int32)
    f_mono = np.zeros(len(t_mono), dtype=np.int32)
    tb, keys = cal_gain.solint_bins(
        t_mono, s_mono, f_mono, solint=solint, combine=combine
    )
    want_tb, want_keys = _solint_bins_spec(
        t_mono, s_mono, f_mono, solint=solint, combine=combine
    )
    assert np.array_equal(tb, want_tb)
    assert keys == want_keys

    # 3. Contiguous multi-scan / multi-field with negative scan IDs
    t_multi = np.r_[
        np.repeat([100.0, 108.0, 116.0], 5),
        np.repeat([200.0, 208.0, 240.0], 5),
        np.repeat([310.0, 318.0], 5),
    ]
    s_multi = np.r_[np.full(15, -1), np.full(15, 2), np.full(10, 5)]
    f_multi = np.r_[np.zeros(15, int), np.ones(15, int), np.zeros(10, int)]
    tb, keys = cal_gain.solint_bins(
        t_multi, s_multi, f_multi, solint=solint, combine=combine
    )
    want_tb, want_keys = _solint_bins_spec(
        t_multi, s_multi, f_multi, solint=solint, combine=combine
    )
    assert np.array_equal(tb, want_tb)
    assert keys == want_keys

    # 4. Random shuffled timestamps, interleaved scans and fields
    for _ in range(10):
        perm = rng.permutation(len(t_multi))
        t_shuf = t_multi[perm]
        s_shuf = s_multi[perm]
        f_shuf = f_multi[perm]
        tb, keys = cal_gain.solint_bins(
            t_shuf, s_shuf, f_shuf, solint=solint, combine=combine
        )
        want_tb, want_keys = _solint_bins_spec(
            t_shuf, s_shuf, f_shuf, solint=solint, combine=combine
        )
        assert np.array_equal(tb, want_tb)
        assert keys == want_keys


@pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
def test_caltable_collist_zero_copy_invalidation_and_ragged_fallback(tmp_path):
    rng = np.random.default_rng(585586)
    gains = (
        1.0
        + 0.1 * rng.standard_normal((3, 4, 8, 2))
        + 1j * 0.1 * rng.standard_normal((3, 4, 8, 2))
    ).astype(np.complex64)
    flags = rng.random((3, 4, 8, 2)) < 0.1
    # Multi-SPW subtable with differing channel counts (8 vs 4) exercises ragged fallback
    sub = {
        "ANTENNA": {"NAME": ["m000", "m001", "m002", "m003"]},
        "FIELD": {"NAME": ["J1939"], "PHASE_DIR": [np.zeros((1, 2))]},
        "SPECTRAL_WINDOW": {
            "NAME": ["spw0", "spw1"],
            "NUM_CHAN": [np.int32(8), np.int32(4)],
            "CHAN_FREQ": [
                np.linspace(1.0e9, 1.7e9, 8),
                np.linspace(2.0e9, 2.3e9, 4),
            ],
            "CHAN_WIDTH": [np.full(8, 1e8), np.full(4, 1e8)],
            "EFFECTIVE_BW": [np.full(8, 1e8), np.full(4, 1e8)],
            "RESOLUTION": [np.full(8, 1e8), np.full(4, 1e8)],
            "TOTAL_BANDWIDTH": [8e8, 4e8],
            "REF_FREQUENCY": [1.0e9, 2.0e9],
            "MEAS_FREQ_REF": [np.int32(5), np.int32(5)],
            "NET_SIDEBAND": [np.int32(1), np.int32(1)],
            "IF_CONV_CHAIN": [np.int32(0), np.int32(0)],
            "FREQ_GROUP": [np.int32(0), np.int32(0)],
            "FREQ_GROUP_NAME": ["", ""],
            "FLAG_ROW": [False, False],
        },
        "OBSERVATION": {"TELESCOPE_NAME": ["MeerKAT"]},
    }
    ct = caltable.from_gains(
        "B", [10.0, 20.0, 30.0], [0, 1, 2, 3], gains, flags, subtables=sub
    )
    bpath = tmp_path / "ragged.B"
    caltable.write(ct, bpath)
    back = caltable.read(bpath)

    # Undefined WEIGHT cells fell back cleanly to [None] * nrows; ragged CHAN_FREQ preserved
    assert back.main["WEIGHT"] == [None] * 12
    assert len(back.solution_frequencies(0)) == 8
    assert len(back.solution_frequencies(1)) == 4
    assert isinstance(back.main["TIME"], list)
    assert isinstance(back.main["CPARAM"], list)
    assert back.params.tobytes() == ct.params.tobytes()
    assert back.flags.tobytes() == ct.flags.tobytes()

    # Zero-copy backing array returned directly before mutation
    p_before = back.params
    assert back.params is p_before

    # In-place mutation of a row's array view updates params immediately
    back.main["FLAG"][0][0, 0] = not bool(back.main["FLAG"][0][0, 0])
    assert bool(back.flags[0, 0, 0]) == bool(back.main["FLAG"][0][0, 0])

    # List element replacement invalidates _ColList._arr and falls back cleanly
    back.main["TIME"][0] = 9.5
    assert back.column("TIME")[0] == 9.5
    new_cell = np.full((8, 2), 3.0 + 4.0j, dtype=np.complex64)
    back.main["CPARAM"][1] = new_cell
    assert np.array_equal(back.params[1], new_cell)

    # Pickle round-trip works cleanly
    unpickled = pickle.loads(pickle.dumps(back))
    assert np.array_equal(unpickled.params, back.params)


@pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
def test_applycal_multi_field_packed_grouping_byte_identical(tmp_path):
    nrow, nchan, nant = 18, 4, 3
    ms = w1.make_ms(tmp_path / "m.ms", nrow, nchan, ncorr=4, flag="tiled", nant=nant)
    with core_ms_write.open_table(ms / "ANTENNA", readonly=False) as ta:
        ta.addrows(nant)
        ta.putcol("NAME", ["m000", "m001", "m002"])
    with core_ms_write.open_table(ms / "FIELD", readonly=False) as tf:
        tf.addrows(3)
        tf.putcol("NAME", ["F0", "F1", "F2"])
        tf.putcol("PHASE_DIR", np.zeros((3, 1, 2), np.float64))
    with core_ms_write.open_table(ms / "POLARIZATION", readonly=False) as tp:
        tp.putcell("CORR_TYPE", 0, np.array([9, 10, 11, 12], np.int32))
    rng = np.random.default_rng(42)
    vis = (
        rng.standard_normal((nrow, nchan, 4))
        + 1j * rng.standard_normal((nrow, nchan, 4))
    ).astype(np.complex64)
    flg = np.zeros(vis.shape, dtype=bool)
    a1 = np.tile([0, 0, 1], 6).astype(np.int32)
    a2 = np.tile([1, 2, 2], 6).astype(np.int32)
    tm_vals = np.repeat(5.0e9 + 8.0 * np.arange(6), 3)
    # Interleaved fields in a single chunk exercises multi-(fid, ddid) 1-D packed grouping
    fids = np.array([2, 0, 1] * 6, dtype=np.int32)
    with core_ms_write.open_table(ms, readonly=False) as tm:
        tm.putcol("ANTENNA1", a1)
        tm.putcol("ANTENNA2", a2)
        tm.putcol("TIME", tm_vals)
        tm.putcol("FIELD_ID", fids)
        tm.putcol("DATA", vis)
        tm.putcol("FLAG", flg)
        tm.putcol("FLAG_ROW", np.zeros(nrow, dtype=bool))
    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as sw:
        ms_freqs = np.asarray(sw.getcol("CHAN_FREQ")[0], dtype=np.float64)

    sub = caltable.subtables_from_ms(ms, single_channel=True)
    gains = np.full((1, nant, 1, 2), 2.0 + 0.0j, np.complex64)
    gtab = caltable.from_gains("G", [5.0e9], [0, 1, 2], gains, subtables=sub)
    gpath = tmp_path / "cal.G"
    caltable.write(gtab, gpath)

    applycal.applycal(ms, [gpath], gainfield=[""], calwt=[False], chunk_rows=64)
    with core_ms.open_table(ms) as t:
        got = t.getcol("CORRECTED_DATA")
    want, _ = cal_apply.apply(
        vis,
        flg,
        tm_vals,
        a1,
        a2,
        ms_freqs,
        [gtab],
        table_fields=[cal_apply.POOLED],
    )
    assert got.tobytes() == want.tobytes()
