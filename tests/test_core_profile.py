# SPDX-License-Identifier: MIT
"""Issue #312: `rang.core_profile`, the per-term seconds of calibrate."""

import time

import numpy as np
from rang import core_profile


@core_profile.timed("read")
def _read(n):
    time.sleep(0.02)
    return core_profile.count_read(np.zeros((n, 4), np.complex64))


@core_profile.timed("write")
def _write(values):
    _read(1)  # a read inside a write is write time, but still counted
    core_profile.count_write(values)


@core_profile.timed("solve")
def _solve():
    time.sleep(0.02)


def test_no_profile_is_a_plain_call():
    assert not core_profile.active()
    assert _read(3).shape == (3, 4)


def test_kinds_do_not_overlap_and_prepare_is_the_rest():
    with core_profile.profile() as p:
        _read(10)
        _solve()
        _write(np.zeros((5, 2), np.float32))
        time.sleep(0.02)
    rec = p.record()
    sec = rec["seconds"]
    assert set(sec) == {"total", "read", "prepare", "solve", "write"}
    assert sec["read"] >= 0.019 and sec["solve"] >= 0.019 and sec["write"] >= 0.019
    assert sec["prepare"] >= 0.019
    parts = sec["read"] + sec["solve"] + sec["write"] + sec["prepare"]
    assert abs(parts - sec["total"]) < 0.005
    assert rec["io"] == {
        "reads": 2,
        "rows_read": 11,
        "read_bytes": 11 * 4 * 8,
        "writes": 1,
        "rows_written": 5,
        "written_bytes": 40,
    }
    assert not core_profile.active()


def test_nested_profiles_both_count():
    with core_profile.profile() as outer:
        _read(1)
        with core_profile.profile() as inner:
            _read(2)
    assert outer.io["reads"] == 2 and inner.io["reads"] == 1
    assert outer.seconds["read"] > inner.seconds["read"] > 0


def test_a_failing_call_still_counts_and_closes():
    @core_profile.timed("solve")
    def bad():
        raise RuntimeError("x")

    with core_profile.profile() as p:
        try:
            bad()
        except RuntimeError:
            pass
        _read(1)
    assert p.io["reads"] == 1  # the failed call left no section open
    assert not core_profile.active()


def test_dev_bench_hashes_reports_without_the_profile():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "tools" / "dev_bench.py"
    spec = importlib.util.spec_from_file_location("dev_bench_312", path)
    bench = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bench)
    step = {"type": "K", "name": "K", "rows": 4}
    with core_profile.profile() as p:
        _read(2)
    profiled = {**step, **p.record()}
    assert bench._stable({"steps": [profiled]}) == {"steps": [step]}
