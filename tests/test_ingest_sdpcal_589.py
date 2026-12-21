# SPDX-License-Identifier: MIT
"""Issue #589: `snel.ingest` validates arguments, opens the archive, checks the
selection, and stages into a temporary sibling directory before replacing an
existing `out` MS (writing `0.0` instead of `+inf` to `SIGMA_SPECTRUM` on zero-
weight averaged cells), and `snel.sdp_cal` handles descending channel
frequencies and missing `G` correction sensors."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import numpy as np
import pytest
from snel import core_ms, core_ms_write, ingest, meerkat, sdp_cal

ROOT = Path(__file__).resolve().parents[1]
_w1_spec = importlib.util.spec_from_file_location(
    "w1_for_589", ROOT / "examples" / "w1_writeback.py"
)
w1 = importlib.util.module_from_spec(_w1_spec)
_w1_spec.loader.exec_module(w1)

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def _install_stub_katpoint(monkeypatch):
    if "katpoint" in sys.modules:
        return
    mod = ModuleType("katpoint")

    class _Timestamp:
        def __init__(self, secs):
            self.secs = np.asarray(secs, dtype=np.float64)

        def to_mjd(self):
            val = 59000.0 + self.secs / 86400.0
            return float(val) if val.ndim == 0 else val

    mod.Timestamp = _Timestamp
    monkeypatch.setitem(sys.modules, "katpoint", mod)


def _make_stub_loader(
    *, n_dumps=4, n_chans=8, zero_first_chan=False, fail_midway=False
):
    ant_list = [
        SimpleNamespace(
            name=f"m{i:03d}",
            position_ecef=(5.109e6 + 90.0 * i, 2.006e6, -3.239e6),
            diameter=13.5,
        )
        for i in range(3)
    ]
    target = SimpleNamespace(
        name="J1939-6342",
        tags=["bpcal"],
        radec=lambda _ts: (0.45, -1.10),
    )
    stamps = 1.7e9 + 8.0 * np.arange(n_dumps, dtype=np.float64)

    class _TimeObj:
        def __init__(self, s):
            self._s = s

        def to_mjd(self):
            return 59000.0 + self._s / 86400.0

    class _Dataset:
        shape = (n_dumps, n_chans, 12)
        timestamps = stamps
        channel_freqs = np.linspace(856e6, 1712e6, n_chans, dtype=np.float64)
        channel_width = (1712e6 - 856e6) / n_chans
        dump_period = 8.0
        ants = ant_list
        observer = "tester"
        experiment_id = "20261217-0001"
        start_time = _TimeObj(stamps[0])
        end_time = _TimeObj(stamps[-1])

        def __init__(self):
            self._empty = False

        def scans(self):
            if self._empty:
                return
            yield (0, "track", target)

    ds = _Dataset()
    a1_pair, a2_pair = meerkat.baselines(len(ant_list), True)
    nbl = len(a1_pair)

    class _Loader:
        states = ("track", "scan")
        min_scan_dumps = 2
        dataset = ds

        def select(self, **kw):
            if kw.get("targets") and "J1939-6342" not in kw["targets"]:
                ds._empty = True

        def iter_chunks(self, dumps=None):
            step = dumps or 2
            for d0 in range(0, n_dumps, step):
                if fail_midway and d0 > 0:
                    raise RuntimeError("simulated mid-ingest stream drop")
                nd = min(step, n_dumps - d0)
                nrow = nd * nbl
                t_mjd_s = (59000.0 * 86400.0) + np.repeat(stamps[d0 : d0 + nd], nbl)
                ws = np.ones((nrow, n_chans, 4), np.float32)
                fl = np.zeros((nrow, n_chans, 4), bool)
                if zero_first_chan:
                    ws[:, :2, :] = 0.0
                    fl[:, :2, :] = True
                yield {
                    "ANTENNA1": np.tile(a1_pair, nd).astype(np.int32),
                    "ANTENNA2": np.tile(a2_pair, nd).astype(np.int32),
                    "TIME": t_mjd_s,
                    "UVW": np.zeros((nrow, 3), np.float64),
                    "DATA": np.ones((nrow, n_chans, 4), np.complex64),
                    "FLAG": fl,
                    "WEIGHT_SPECTRUM": ws,
                    "SCAN_NUMBER": np.ones(nrow, np.int32),
                    "FIELD_ID": np.zeros(nrow, np.int32),
                }

    return _Loader()


def test_ingest_overwrite_preserves_existing_ms_on_invalid_args_or_failure(
    tmp_path, monkeypatch
):
    _install_stub_katpoint(monkeypatch)
    monkeypatch.setattr(
        meerkat,
        "open_mvf",
        lambda src, **_kw: (
            (_ for _ in ()).throw(FileNotFoundError(src))
            if "missing" in str(src)
            else _make_stub_loader()
        ),
    )

    out = tmp_path / "keep.ms"
    ingest.ingest("stub.rdb", out, quack=0)
    sentinel = out / "table.dat"
    orig_bytes = sentinel.read_bytes()

    for src, kw in (
        ("stub.rdb", {"chanbin": 0}),
        ("stub.rdb", {"timebin": -2.0}),
        ("stub.rdb", {"chanbin": True}),
        ("missing.rdb", {}),
        ("stub.rdb", {"targets": ["NO_SUCH_FIELD"]}),
    ):
        with pytest.raises((ingest.IngestError, OSError, ValueError)):
            ingest.ingest(src, out, overwrite=True, **kw)
        assert sentinel.is_file() and sentinel.read_bytes() == orig_bytes

    # Mid-stream failure during iter_chunks also leaves `out` intact and cleans up partial dir.
    monkeypatch.setattr(
        meerkat,
        "open_mvf",
        lambda _src, **_kw: _make_stub_loader(fail_midway=True),
    )
    with pytest.raises(RuntimeError, match="mid-ingest"):
        ingest.ingest("stub.rdb", out, overwrite=True, quack=0)
    assert sentinel.is_file() and sentinel.read_bytes() == orig_bytes
    assert not list(tmp_path.glob(".keep.ms.partial-*"))


def test_ingest_overwrite_refuses_non_directory_target_without_deleting_it(
    tmp_path, monkeypatch
):
    _install_stub_katpoint(monkeypatch)
    monkeypatch.setattr(meerkat, "open_mvf", lambda _src, **_kw: _make_stub_loader())
    f = tmp_path / "precious.txt"
    f.write_text("do not delete", encoding="utf-8")
    with pytest.raises(ingest.IngestError, match="not a directory"):
        ingest.ingest("stub.rdb", f, overwrite=True, quack=0)
    assert f.read_text(encoding="utf-8") == "do not delete"


def test_ingest_averaged_zero_weight_sigma_spectrum_is_zero_not_inf(
    tmp_path, monkeypatch
):
    _install_stub_katpoint(monkeypatch)
    monkeypatch.setattr(
        meerkat,
        "open_mvf",
        lambda _src, **_kw: _make_stub_loader(zero_first_chan=True),
    )
    out = tmp_path / "avg_zero.ms"
    ingest.ingest("stub.rdb", out, chanbin=2, quack=0)
    with core_ms.open_table(str(out)) as t:
        ws = t.getcol("WEIGHT_SPECTRUM")
        sigsp = t.getcol("SIGMA_SPECTRUM")
        sig = t.getcol("SIGMA")
    assert np.isfinite(sigsp).all()
    assert np.isfinite(sig).all()
    assert (sigsp[ws == 0] == 0.0).all()


def test_sdp_cal_channel_index_supports_descending_frequencies():
    desc = np.linspace(1.712e9, 0.856e9, 32)
    sub = desc[5:21]
    got = sdp_cal.channel_index(desc, sub)
    assert np.array_equal(got, np.arange(5, 21))
    got_rev = sdp_cal.channel_index(desc, sub[::-1])
    assert np.array_equal(desc[got_rev], sub[::-1])


def test_sdp_cal_refuses_when_all_g_correction_sensors_are_missing(
    tmp_path, monkeypatch
):
    _install_stub_katpoint(monkeypatch)
    if "katdal" not in sys.modules:
        katdal_mod = ModuleType("katdal")
        apply_mod = ModuleType("katdal.applycal")
        apply_mod.INVALID_GAIN = object()
        katdal_mod.applycal = apply_mod
        monkeypatch.setitem(sys.modules, "katdal", katdal_mod)
        monkeypatch.setitem(sys.modules, "katdal.applycal", apply_mod)

    ms = w1.make_ms(tmp_path / "sdp.ms", 6, 8, ncorr=4, flag="tiled", nant=3)
    freqs = np.linspace(900e6, 1600e6, 8, dtype=np.float64)
    with core_ms_write.open_table(ms / "ANTENNA", readonly=False) as ta:
        ta.addrows(3)
        ta.putcol("NAME", ["m000", "m001", "m002"])
    with core_ms_write.open_table(ms / "FIELD", readonly=False) as tf:
        tf.addrows(1)
        tf.putcol("NAME", ["CAL"])
        tf.putcol("PHASE_DIR", np.zeros((1, 1, 2), np.float64))
    with core_ms_write.open_table(ms / "SPECTRAL_WINDOW", readonly=False) as tsw:
        tsw.putcell("CHAN_FREQ", 0, freqs)

    class _FakeGProduct:
        def segments(self):
            return [(slice(0, 2), object())]

    fake_ds = SimpleNamespace(
        spectral_windows=[SimpleNamespace(channel_freqs=freqs)],
        select=lambda **_kw: None,
        timestamps=np.array([1.7e9, 1.7e9 + 8.0, 1.7e9 + 16.0]),
        sensor={"Calibration/Products/l1/G": _FakeGProduct()},
    )
    with pytest.raises(sdp_cal.SdpCalError, match="no .*G|correction"):
        sdp_cal.solutions(fake_ds, ms, products=("G",))
