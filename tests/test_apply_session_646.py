# SPDX-License-Identifier: MIT
"""Issue #646: an apply keeps its caller's lock, and unreadable weights stop
it before it writes anything."""

import importlib.util
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from snel import applycal, core_ms, core_ms_write, core_pipeline, core_writeback
from snel.formats import quartical_store

_spec = importlib.util.spec_from_file_location(
    "c4b_applycal", Path(__file__).with_name("test_c4b_applycal.py")
)
c4b = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(c4b)

CHUNK = 13


def _apply(ms, table, **kwargs):
    return applycal.applycal(ms, [table], chunk_rows=CHUNK, **kwargs)


@pytest.mark.parametrize("name", ["SIGMA", "WEIGHT"])
def test_unreadable_weights_stop_before_the_first_write(tmp_path, monkeypatch, name):
    ms = c4b.make_ms(tmp_path / "x.ms")
    table = c4b.two_field(ms)
    getcol = core_ms_write.Table.getcol

    def read(self, column, startrow=0, nrow=-1, *args, **kwargs):
        if column == name and startrow + nrow > 100:
            raise OSError("short read")
        return getcol(self, column, startrow, nrow, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(core_ms_write.Table, "getcol", read)
        with pytest.raises(OSError, match="short read"):
            _apply(ms, table, calwt=True)
    with core_ms.open_table(ms) as t:
        assert "CORRECTED_DATA" not in t.colnames()


def _complex_store(ms, path):
    """A `complex` term solved on field 1: one gain per antenna and hand."""
    rows = np.flatnonzero(c4b.column(ms, "FIELD_ID") == 1)
    scan = np.unique(c4b.column(ms, "SCAN_NUMBER")[rows])
    assert len(scan) == 1
    freq = c4b.column(ms / "SPECTRAL_WINDOW", "CHAN_FREQ")[0]
    _, _, gain_time, gain_freq = core_pipeline.solution_grid(
        np.sort(c4b.column(ms, "TIME")[rows]), c4b.NCHAN, freq, 100, c4b.NCHAN
    )
    gains = np.zeros((1, 1, c4b.NANT, 1, 2, 2), complex)
    gains[..., 0, 0] = gains[..., 1, 1] = 1.5 + 0.1 * np.arange(c4b.NANT)[:, None]
    part = quartical_store.complex_partition(
        gains,
        np.zeros((1, 1, c4b.NANT, 1), np.int8),
        gain_time,
        gain_freq,
        [f"m{a:03d}" for a in range(c4b.NANT)],
        name="G",
        field_id=1,
        field_name="TGT",
        scan=int(scan[0]),
        ddid=0,
    )
    quartical_store.write({"G": [part]}, path)
    return path


_WRITER = """
import sys
from snel import core_ms_write
try:
    core_ms_write.open_table(sys.argv[1], readonly=False, lock_attempts=1, lock_wait=0)
except OSError as exc:
    print("locked" if "locked" in str(exc) else exc)
else:
    print("opened")
"""


@pytest.mark.parametrize("kind", ["casa", "complex"])
def test_an_apply_keeps_the_callers_lock(tmp_path, monkeypatch, kind):
    ms = c4b.make_ms(tmp_path / "x.ms")
    table = c4b.two_field(ms)
    store = _complex_store(ms, tmp_path / "gains.qc")

    def other_writer():
        argv = [sys.executable, "-c", _WRITER, str(ms)]
        done = subprocess.run(argv, check=False, capture_output=True, text=True)
        return done.stdout.strip()

    seen = []

    def watch(owner, name):  # called right after the apply reads the layout
        call = getattr(owner, name)

        def watched(*args):
            seen.append(other_writer())
            return call(*args)

        monkeypatch.setattr(owner, name, watched)

    if kind == "casa":
        watch(applycal, "ms_info")
    else:
        watch(core_writeback.WriteBack, "chunks")
    with core_writeback.WriteBack(ms) as w:
        assert other_writer() == "locked"
        if kind == "casa":
            applycal.applycal_groups(
                ms,
                [{"gaintable": [table], "calwt": True}],
                session=w,
                tap=lambda *_: seen.append(other_writer()),
            )
        else:
            applycal.apply_complex(ms, store, "G", (100, c4b.NCHAN), session=w)
        seen.append(other_writer())
    assert seen and set(seen) == {"locked"}
    assert other_writer() == "opened"
