# SPDX-License-Identifier: MIT
"""Issue #469: with calwt on, the CASA apply reads WEIGHT and
WEIGHT_SPECTRUM only for the rows calwt does not write (on the MS's
thread, `_keep_old`), evaluates a one-channel G or T table's weight scale
at the first channel only, keeps the weight spectrum at one channel while
every channel is the same, and takes WEIGHT's channel median with
`np.partition`. The bytes must be those of the full computation: checked
here against main's arithmetic (every channel evaluated, the spectrum
repeated over the channels, `np.sort`), and on the dev fixtures by
`tools/dev_bench.py` (research/results/apply-calwt-fast/README.md)."""

import numpy as np
import pytest
from rang import applycal, cal_apply, core_ms, core_ms_write, core_tasks
from rang import core_writeback as wb
from test_c4b_applycal import NCHAN, NROW, column, g_table, make_ms

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)

COLUMNS = ("CORRECTED_DATA", "FLAG", "WEIGHT", "WEIGHT_SPECTRUM")


def _sort_median(ws):
    """main's `_median_over_channels`."""
    n = ws.shape[1]
    return np.sort(ws, axis=1)[:, (n - 1) // 2, :]


@pytest.mark.parametrize("nchan", [1, 2, 3, 8, 9, 64])
def test_the_partition_median_is_the_sort_median_bit_for_bit(nchan):
    rng = np.random.default_rng(469 + nchan)
    ws = rng.uniform(0, 5, (50, nchan, 4)).astype(np.float32)
    ws[:10] = np.round(ws[:10])  # ties
    ws[10:15] = 0.0
    ws[15:18, ::2] = -0.0
    ws[18:20, :1] = np.nan
    ws[20:22] = np.nan
    ws[22:24, -1:] = np.inf
    ws[24:26] = rng.uniform(0, 5, (2, 1, 4)).astype(np.float32)  # flat rows
    got = applycal._median_over_channels(ws)
    assert got.tobytes() == _sort_median(ws).tobytes()


def _full_scale(table, ms, spw=0):
    """main's G or T weight scale: the kernel on every channel."""
    with core_ms.open_table(ms) as t:
        time, a1, a2 = (t.getcol(k) for k in ("TIME", "ANTENNA1", "ANTENNA2"))
    freqs = applycal.ms_info(ms)["chan_freq"][spw]
    ones = np.ones((len(time), len(freqs), 4), np.complex64)
    g, _ = cal_apply.apply(ones, False, time, a1, a2, freqs, [table], spw=spw,
                           interp=["linear"], direction="corrupt", nant=4,
                           table_fields=[cal_apply.POOLED])  # fmt: skip
    return (np.abs(g.astype(np.complex128)) ** 2).astype(np.float32)


@pytest.mark.parametrize("kind", ["G", "T"])
def test_a_one_channel_table_scales_every_channel_as_the_first(tmp_path, kind):
    ms = make_ms(tmp_path / "x.ms")
    flag = np.zeros((1, 4, 1, 1 if kind == "T" else 2), bool)
    flag[0, 2, 0, 0] = True  # a flagged receptor: scale 1 on that side
    table = g_table(ms, kind=kind, flag=flag)
    with core_ms.open_table(ms) as t:
        chunk = {k: t.getcol(k) for k in ("TIME", "ANTENNA1", "ANTENNA2")}
    freqs = applycal.ms_info(ms)["chan_freq"][0]
    got = applycal._weight_scale(
        kind, table, "linear", 0, cal_apply.POOLED, chunk, freqs, 4
    )
    assert got.shape == (NROW, 1, 4)
    full = _full_scale(table, ms)
    assert full.shape == (NROW, NCHAN, 4)
    assert np.broadcast_to(got, full.shape).tobytes() == full.tobytes()


def _with_spectra(ms, sigma_spectrum=False):
    """WEIGHT_SPECTRUM (and SIGMA_SPECTRUM) holding values unlike WEIGHT's
    and SIGMA's, so a row that keeps its old weights is told apart."""
    rng = np.random.default_rng(4690)
    with wb.WriteBack(ms) as session:
        session.ensure_column("WEIGHT_SPECTRUM")
        session.write(
            "WEIGHT_SPECTRUM",
            0,
            rng.uniform(3, 9, (NROW, NCHAN, 4)).astype(np.float32),
        )
        if sigma_spectrum:
            session.ensure_column("SIGMA_SPECTRUM")
            session.write(
                "SIGMA_SPECTRUM",
                0,
                rng.uniform(0.5, 2, (NROW, NCHAN, 4)).astype(np.float32),
            )
    return ms


def _main_weights(ms, tables, rows, sigma_spectrum):
    """main's calwt arithmetic on `rows` (one table list, all weighted, one
    field and window): the reset spectrum over every channel times each
    table's every-channel scale, WEIGHT its sorted channel median."""
    sigma = column(ms, "SIGMA")[rows]
    sigsp = column(ms, "SIGMA_SPECTRUM")[rows] if sigma_spectrum else None
    _, ws = applycal._reset_weights(sigma, sigsp, NCHAN, True)
    for t in tables:
        ws = (ws * _full_scale(t, ms)[rows]).astype(np.float32)
    return ws, _sort_median(ws)


CASES = {
    # rows of the field not selected keep their weights
    "part": {"field": ["TGT"]},
    # every row selected and corrected: nothing old is read
    "all": {"field": None},
    "all-sigma-spectrum": {"field": None, "sigma_spectrum": True},
    # a table covers no row: every row keeps its weights
    "uncovered": {"field": None, "uncovered": True},
    # two groups, calwt on the first only
    "groups": {"groups": True},
}


@pytest.mark.parametrize("overlap", [False, True])
@pytest.mark.parametrize("name", list(CASES))
def test_calwt_writes_its_rows_and_keeps_the_others(
    tmp_path, monkeypatch, name, overlap
):
    case = CASES[name]
    sigma_spectrum = case.get("sigma_spectrum", False)
    ms = _with_spectra(make_ms(tmp_path / "x.ms"), sigma_spectrum)
    before = {k: column(ms, k) for k in ("WEIGHT", "WEIGHT_SPECTRUM")}
    g = g_table(ms)
    reads = []
    keep_old = applycal._keep_old

    def spy(source, part, column_name):
        reads.append(part is not None and part.get("wkeep") is not None)
        return keep_old(source, part, column_name)

    monkeypatch.setattr(applycal, "_keep_old", spy)
    ex = core_tasks.Executor(overlap=overlap)
    field = column(ms, "FIELD_ID")
    if case.get("groups"):
        groups = [
            {"gaintable": [g], "calwt": [True], "field": [0]},
            {"gaintable": [g], "calwt": [False], "field": [1]},
        ]
        applycal.applycal_groups(ms, groups, chunk_rows=7, executor=ex)
        written = field == 0
    else:
        tables = [g]
        if case.get("uncovered"):
            other = g_table(ms, field_id=1)
            other.main["SPECTRAL_WINDOW_ID"] = [1] * len(
                other.main["SPECTRAL_WINDOW_ID"]
            )
            tables.append(other)
        applycal.applycal(ms, tables, calwt=[True], field=case["field"],
                          chunk_rows=7, executor=ex)  # fmt: skip
        if case.get("uncovered"):
            written = np.zeros(NROW, bool)
        elif case["field"] is None:
            written = np.ones(NROW, bool)
        else:
            written = field == 1
    after = {k: column(ms, k) for k in ("WEIGHT", "WEIGHT_SPECTRUM")}
    for k in after:
        assert after[k][~written].tobytes() == before[k][~written].tobytes()
    if written.any():
        ws, w = _main_weights(ms, [g], written, sigma_spectrum)
        assert after["WEIGHT_SPECTRUM"][written].tobytes() == ws.tobytes()
        assert after["WEIGHT"][written].tobytes() == w.tobytes()
        assert not np.array_equal(after["WEIGHT"][written], before["WEIGHT"][written])
    # the old weights are read exactly when a chunk has a row calwt does not write
    assert any(reads) is bool((~written).any())
