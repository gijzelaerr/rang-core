# SPDX-License-Identifier: MIT
"""Step L7 (#206): `rang-core line uvcontsub`, pre-gate L-0 of gate L-1
(research/l1-line-gate.md section 3): a polynomial continuum removed to
1e-6 of its amplitude on line-free channels, the line left as it was,
weights used, a second fit refused and an interrupted fit resumed once."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest
from rang import core_cli, core_ms, core_ms_write, line, line_fit
from rang import core_writeback as wb

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "w1_writeback", ROOT / "examples/w1_writeback.py"
)
w1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w1)

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
NROW, NCHAN = 120, 64
LINE = slice(28, 36)  # channels 28-35 hold the line


def column(ms, name):
    with core_ms.open_table(ms) as t:
        return t.getcol(name)


def freqs(ms):
    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as t:
        return np.asarray(t.getcol("CHAN_FREQ")[0], float)


def continuum_ms(path, order=1, seed=1):
    """CORRECTED_DATA = a random polynomial of `order` in frequency per row
    and correlation (complex), plus a Gaussian line in channels 28-35;
    no flags. Returns (ms, continuum, line)."""
    ms = w1.make_ms(path, NROW, NCHAN, flag="tiled")
    f = freqs(ms)
    x = (f - f.mean()) / (f.max() - f.min())
    rng = np.random.default_rng(seed)
    coef = rng.standard_normal((NROW, 4, order + 1, 2)) @ np.array([1, 1j])
    cont = np.einsum("rpk,ck->rcp", coef * 5, np.vander(x, order + 1, increasing=True))
    profile = np.zeros(NCHAN)
    c = np.arange(NCHAN)
    profile[LINE] = np.exp(-0.5 * ((c[LINE] - 31.5) / 1.5) ** 2)
    signal = (0.3 + 0.2j) * profile[None, :, None] * np.ones((NROW, 1, 4))
    values = (cont + signal).astype(np.complex64)
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("FLAG", np.zeros((NROW, NCHAN, 4), bool))
        t.putcol("FLAG_ROW", np.zeros(NROW, bool))
    with wb.WriteBack(ms, stage="test") as w:
        w.ensure_column("CORRECTED_DATA", init=lambda s, n: values[s : s + n])
    return ms, cont, signal


def test_channel_selection_reads_casa_ranges():
    f = 1.40e9 + 1e6 * np.arange(20)
    sel = line_fit.channel_selection("0:2~4;10", f)
    assert np.flatnonzero(sel).tolist() == [2, 3, 4, 10]
    sel = line_fit.channel_selection("1402~1404.5MHz", f)
    assert np.flatnonzero(sel).tolist() == [2, 3, 4]
    assert line_fit.channel_selection("", f).all()
    with pytest.raises(ValueError, match="spectral window 0"):
        line_fit.channel_selection("1:2~4", f)
    with pytest.raises(ValueError, match="run from 0 to 19"):
        line_fit.channel_selection("15~25", f)


@pytest.mark.parametrize("order", [0, 1, 2])
def test_the_continuum_goes_and_the_line_stays(tmp_path, order):
    ms, cont, signal = continuum_ms(tmp_path / "x.ms", order)
    out = line.uv_contsub(ms, exclude=f"{LINE.start}~{LINE.stop - 1}", order=order)
    assert out["fit_channels"] == NCHAN - 8
    got = column(ms, "CORRECTED_DATA").astype(np.complex128)
    scale = np.abs(cont).max()
    free = np.ones(NCHAN, bool)
    free[LINE] = False
    # L-0, L7: the continuum removed to 1e-6 of its amplitude, the line kept.
    assert np.abs(got[:, free]).max() <= 1e-6 * scale
    assert np.abs(got[:, LINE] - signal[:, LINE]).max() <= 1e-6 * scale
    assert not column(ms, "FLAG").any()
    state = line.subtraction_state(ms, keyword=line.CONTSUB_KEYWORD)
    assert state["state"] == "subtracted" and state["order"] == order
    with pytest.raises(line.LineError, match="second fit is refused"):
        line.uv_contsub(ms, order=order)


def test_weights_and_flags_decide_the_fit(tmp_path):
    ms, cont, _ = continuum_ms(tmp_path / "x.ms", order=1)
    data = column(ms, "CORRECTED_DATA")
    flag = np.zeros((NROW, NCHAN, 4), bool)
    # An outlier on channel 5 of every row: flagged in the first half of
    # the rows, given zero weight in the second, so neither fit sees it.
    data[:, 5] += 100
    flag[: NROW // 2, 5] = True
    ws = np.ones((NROW, NCHAN, 4), np.float32)
    ws[NROW // 2 :, 5] = 0
    # Row 7, correlation 2: one usable channel left, so no order-1 fit.
    flag[7, 1:, 2] = True
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("FLAG", flag)
    with wb.WriteBack(ms, stage="test") as w:
        w.write("CORRECTED_DATA", 0, data)
        w.ensure_column("WEIGHT_SPECTRUM", init=lambda s, n: ws[s : s + n])
    line.uv_contsub(ms, exclude="28~35")
    got = column(ms, "CORRECTED_DATA").astype(np.complex128)
    keep = np.ones(NCHAN, bool)
    keep[LINE] = keep[5] = False
    fitted = np.ones((NROW, 4), bool)
    fitted[7, 2] = False
    scale = np.abs(cont).max()
    assert np.abs(got[:, keep][fitted[:, None, :].repeat(keep.sum(), 1)]).max() <= (
        1e-6 * scale
    )
    # The unfitted row and correlation is flagged on every channel and kept.
    new_flag = column(ms, "FLAG")
    assert new_flag[7, :, 2].all()
    assert np.array_equal(got[7, :, 2], data[7, :, 2].astype(np.complex128))
    assert np.array_equal(new_flag[~fitted[:, None, :].repeat(NCHAN, 1)].all(), True)
    others = np.ones((NROW, 4), bool)
    others[7, 2] = False
    assert np.array_equal(new_flag[:, :, :][others[:, None, :].repeat(NCHAN, 1)],
                          flag[others[:, None, :].repeat(NCHAN, 1)])  # fmt: skip


def test_too_few_line_free_channels_are_refused(tmp_path):
    ms, _, _ = continuum_ms(tmp_path / "x.ms")
    with pytest.raises(line.LineError, match="needs at least 3"):
        line.uv_contsub(ms, fitspw="0~1", order=2)


def test_an_interrupted_fit_resumes_once_and_other_settings_are_refused(
    tmp_path, monkeypatch
):
    ms, cont, _ = continuum_ms(tmp_path / "x.ms")

    class Stop(Exception):
        pass

    flushed = []

    def stop(event, name, start, n):
        if name == "CORRECTED_DATA" and event == "flushed":
            flushed.append(start)
            if len(flushed) == 2:
                raise Stop

    real = wb.WriteBack
    monkeypatch.setattr(
        line.wb, "WriteBack", lambda *a, **k: real(*a, **{**k, "on_chunk": stop})
    )
    with pytest.raises(Stop):
        line.uv_contsub(ms, exclude="28~35", chunk_rows=40)
    monkeypatch.setattr(line.wb, "WriteBack", real)
    with pytest.raises(line.LineError, match="other settings"):
        line.uv_contsub(ms, exclude="28~35", order=2, chunk_rows=40)
    out = line.uv_contsub(ms, exclude="28~35", chunk_rows=40)
    assert out["resumed_from"] == 40
    got = column(ms, "CORRECTED_DATA").astype(np.complex128)
    free = np.ones(NCHAN, bool)
    free[LINE] = False
    assert np.abs(got[:, free]).max() <= 1e-6 * np.abs(cont).max()


def test_command_line(tmp_path):
    ms, cont, _ = continuum_ms(tmp_path / "x.ms")
    core_cli.dispatch(["line", "uvcontsub", str(ms), "--fitspw", "0~27;36~63"])
    got = column(ms, "CORRECTED_DATA").astype(np.complex128)
    assert np.abs(got[:, :28]).max() <= 1e-6 * np.abs(cont).max()
