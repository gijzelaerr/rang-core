# SPDX-License-Identifier: MIT
"""Step L5 (#202): `rang-core line subtract`, pre-gate L-0 of gate L-1
(research/l1-line-gate.md section 3): bit-identical to NumPy, a second
subtraction refused, `--add` and an interrupted run resumed exactly once."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest
from rang import core_cli, core_ms, core_ms_write, line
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
NROW, NCHAN = 180, 16


def make_ms(path):
    ms = w1.make_ms(path, NROW, NCHAN, flag="tiled")
    rng = np.random.default_rng(20261214)
    shape = (NROW, NCHAN, 4)
    corrected = (rng.standard_normal(shape) + 1j * rng.standard_normal(shape)) * 3
    model = rng.standard_normal(shape) + 1j * rng.standard_normal(shape)
    with wb.WriteBack(ms, stage="test") as w:
        w.ensure_column("CORRECTED_DATA", init=lambda s, n: corrected[s : s + n])
        w.ensure_column("MODEL_DATA", init=lambda s, n: model[s : s + n])
    return ms


def column(ms, name):
    with core_ms.open_table(ms) as t:
        return t.getcol(name)


def test_subtract_is_numpy_bit_for_bit_and_refuses_a_second(tmp_path):
    ms = make_ms(tmp_path / "x.ms")
    before, model = column(ms, "CORRECTED_DATA"), column(ms, "MODEL_DATA")
    data = column(ms, "DATA")
    out = line.subtract_model(ms, chunk_rows=50)
    assert out == {"direction": "subtract", "rows": NROW, "resumed_from": 0}
    after = column(ms, "CORRECTED_DATA")
    assert after.dtype == np.complex64
    assert after.tobytes() == np.subtract(before, model).tobytes()
    assert np.array_equal(column(ms, "DATA"), data)  # DATA never written
    state = line.subtraction_state(ms)
    assert state == {"model": "MODEL_DATA", "state": "subtracted", "rows_done": NROW}
    with pytest.raises(line.LineError, match="second subtraction is refused"):
        line.subtract_model(ms)
    assert column(ms, "CORRECTED_DATA").tobytes() == after.tobytes()
    # Adding back is NumPy's addition and clears the guard.
    line.subtract_model(ms, add=True)
    assert column(ms, "CORRECTED_DATA").tobytes() == np.add(after, model).tobytes()
    assert line.subtraction_state(ms) is None
    with pytest.raises(line.LineError, match="nothing to add back"):
        line.subtract_model(ms, add=True)


def test_missing_corrected_is_data_and_missing_model_is_refused(tmp_path):
    ms = w1.make_ms(tmp_path / "x.ms", NROW, NCHAN, flag="tiled")
    with pytest.raises(line.LineError, match="no MODEL_DATA"):
        line.subtract_model(ms)
    model = np.full((NROW, NCHAN, 4), 0.5 + 0.25j, np.complex64)
    with wb.WriteBack(ms, stage="test") as w:
        w.ensure_column("MODEL_DATA", init=lambda s, n: model[s : s + n])
    line.subtract_model(ms)
    want = np.subtract(column(ms, "DATA"), model)
    assert column(ms, "CORRECTED_DATA").tobytes() == want.tobytes()
    with pytest.raises(line.LineError, match="never writes DATA"):
        line.subtract_model(ms, column="DATA")


def test_an_interrupted_run_resumes_and_subtracts_every_row_once(tmp_path, monkeypatch):
    ms = make_ms(tmp_path / "x.ms")
    before, model = column(ms, "CORRECTED_DATA"), column(ms, "MODEL_DATA")

    class Stop(Exception):
        pass

    seen = []

    def stop_in_second_chunk(event, name, start, n):
        # Killed after the second chunk's write is flushed, before the row
        # count moves on: the chunk must be put back, not subtracted twice.
        if name == "CORRECTED_DATA" and event == "flushed":
            seen.append(start)
            if len(seen) == 2:
                raise Stop

    real = wb.WriteBack

    def hooked(*args, **kwargs):
        return real(*args, **{**kwargs, "on_chunk": stop_in_second_chunk})

    monkeypatch.setattr(line.wb, "WriteBack", hooked)
    with pytest.raises(Stop):
        line.subtract_model(ms, chunk_rows=50)
    monkeypatch.setattr(line.wb, "WriteBack", real)
    state = line.subtraction_state(ms)
    assert state["state"] == "subtracting" and state["rows_done"] == 50
    out = line.subtract_model(ms, chunk_rows=50)
    assert out["resumed_from"] == 50
    want = np.subtract(before, model)
    assert column(ms, "CORRECTED_DATA").tobytes() == want.tobytes()
    assert not any(wb.flagversions.root(ms).glob("rang-line-*"))


def test_an_add_cannot_start_over_an_unfinished_subtraction(tmp_path):
    ms = make_ms(tmp_path / "x.ms")

    class Stop(Exception):
        pass

    def stop(lo, n):
        raise Stop

    with pytest.raises(Stop):
        line.subtract_model(ms, chunk_rows=50, on_chunk=stop)
    with pytest.raises(line.LineError, match="interrupted subtract"):
        line.subtract_model(ms, add=True)


def test_command_line(tmp_path, capsys):
    ms = make_ms(tmp_path / "x.ms")
    before, model = column(ms, "CORRECTED_DATA"), column(ms, "MODEL_DATA")
    core_cli.dispatch(["line", "subtract", str(ms)])
    after = column(ms, "CORRECTED_DATA")
    assert after.tobytes() == np.subtract(before, model).tobytes()
    with pytest.raises(SystemExit) as exc:
        core_cli.dispatch(["line", "subtract", str(ms)])
    assert exc.value.code == 2
    assert "refused" in capsys.readouterr().err
    core_cli.dispatch(["line", "subtract", str(ms), "--add"])
    assert line.subtraction_state(ms) is None
