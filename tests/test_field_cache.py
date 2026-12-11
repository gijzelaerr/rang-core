# SPDX-License-Identifier: MIT
"""Issue #78 (research/cal-io-fast.md): `rang.core_fieldcache` serves a
calibrate run's field columns from one read per field, follows every FLAG
write, and leaves every table and MS column bit for bit as without it."""

import hashlib
import shutil

import numpy as np
import pytest
from rang import cal_chain, core_fieldcache, core_ms, core_ms_write, core_profile
from rang import core_writeback as wb
from rang.formats import flagversions
from test_c2e_calibrate import calibrator_ms, reference_terms, same_table

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)

COLUMNS = ("DATA", "FLAG", "FLAG_ROW", "WEIGHT", "SIGMA", "CORRECTED_DATA")


def _sha(ms, name):
    with core_ms.open_table(ms) as t:
        if name not in t.colnames():
            return None
        return hashlib.sha256(
            np.ascontiguousarray(t.getcol(name)).tobytes()
        ).hexdigest()


@pytest.fixture(scope="module")
def src(tmp_path_factory):
    return calibrator_ms(tmp_path_factory.mktemp("fc") / "x.ms", seed=78)


def _fields(ms):
    with core_ms.open_table(ms) as t:
        return np.asarray(t.getcol("FIELD_ID"))


def test_reads_equal_the_ms_and_follow_writes(src, tmp_path):
    ms = shutil.copytree(src, tmp_path / "x.ms")
    field = _fields(ms)
    rows = np.flatnonzero(field == 0)
    with core_ms.open_table(ms) as t:
        want = {n: t.getcol(n) for n in ("DATA", "FLAG", "TIME", "UVW")}
    pick = rows[::3][::-1]  # any order, as getcol_rows
    with core_fieldcache.active(
        ms, rows, field[rows], {"DATA", "FLAG", "TIME", "UVW"}
    ) as c:
        assert c is not None
        with core_profile.profile() as p, core_ms.open_table(ms) as t:
            for n, v in want.items():
                assert np.array_equal(t.getcol_rows(n, pick), v[pick]), n
            sliced = t.getcol_rows("DATA", pick, chans=slice(2, 9))
            assert np.array_equal(sliced, want["DATA"][pick][:, 2:9])
            first = int(rows[0])
            assert np.array_equal(
                t.getcol("FLAG", first, 2), want["FLAG"][first : first + 2]
            )
            other = np.flatnonzero(field != 0)[:3]  # not cached: from the MS
            assert np.array_equal(t.getcol_rows("DATA", other), want["DATA"][other])
        assert p.io["cache_fills"] == 4 and p.io["cache_reads"] >= 5
        assert c.stats["misses"] >= 1
        # A FLAG write through a write-back session reaches the cache.
        new = ~want["FLAG"][rows[:5]]
        with wb.WriteBack(ms, stage="test") as w:
            for k, r in enumerate(rows[:5]):
                w.write_flags(int(r), new[k : k + 1])
            assert np.array_equal(w.read_rows("FLAG", rows[:5]), new)
        with core_ms.open_table(ms) as t:
            assert np.array_equal(t.getcol_rows("FLAG", rows[:5]), new)
            # ... and a restore of the flag version (putcol) too.
        flagversions.restore(ms, "rang_original")
        with core_ms.open_table(ms) as t:
            assert np.array_equal(
                t.getcol_rows("FLAG", rows[:5]), want["FLAG"][rows[:5]]
            )
        # A write the cache does not follow (putcell) forgets the column.
        with core_ms_write.open_table(ms, readonly=False) as t:
            t.putcell("TIME", int(rows[0]), 1.0)
        with core_ms.open_table(ms) as t:
            assert t.getcol_rows("TIME", rows[:1])[0] == 1.0
        directory = c.directory
        assert directory.is_dir()
    assert not directory.exists()


def test_off_and_nested(src, tmp_path, monkeypatch):
    ms = tmp_path / "x.ms"
    rows = np.arange(3)
    monkeypatch.setenv("RANG_FIELD_CACHE", "0")
    with core_fieldcache.active(ms, rows, rows, {"DATA"}) as c:
        assert c is None
    monkeypatch.delenv("RANG_FIELD_CACHE")
    shutil.copytree(src, ms)
    with (
        core_fieldcache.active(ms, rows, rows, {"DATA"}) as c,
        core_fieldcache.active(ms, rows, rows, {"DATA"}) as inner,
    ):
        assert c is not None and inner is None


def _chain(ms, out, terms, **kw):
    return cal_chain.run(ms, terms, out_dir=out, weight_column="WEIGHT", **kw)


def _terms_with_flag_writers():
    """The C2e chain with B re-solved after A's flags and an extend term
    after it (which flags most of this small fixture), so every FLAG
    writer of the chain runs, and is read back, with the cache on."""
    terms = reference_terms()
    b2 = dict(terms[2], name="B2")
    return [*terms[:4], b2, {"type": "extend", "name": "E", "fields": [0]}, terms[4]]


@pytest.mark.parametrize("solver_flags", [False, True])
def test_the_chain_is_bit_for_bit_with_and_without_the_cache(
    src, tmp_path, monkeypatch, solver_flags
):
    kw = {}
    if solver_flags:
        from test_solver_flags import _cfg

        kw["solver_flags"] = _cfg(min_cells=0, tripwire=1.0)
    arms = {}
    for arm in ("on", "off"):
        monkeypatch.setenv("RANG_FIELD_CACHE", "1" if arm == "on" else "0")
        ms = shutil.copytree(src, tmp_path / arm / "x.ms")
        # With solver flags, the C2e chain: its G and B solves write FLAG as
        # they go and A reads it. (B2 after A with solver flags failed the
        # same way with the cache on and off, issue #431, fixed in
        # `solver_flags.rounds`; tests/test_solver_flags.py runs it.)
        terms = reference_terms() if solver_flags else _terms_with_flag_writers()
        result = _chain(ms, tmp_path / arm / "tables", terms, **kw)
        arms[arm] = (ms, result)
    (on, r_on), (off, r_off) = arms["on"], arms["off"]
    names = ("K", "G", "B", "F", "F.append") + (() if solver_flags else ("B2",))
    for name in names:
        same_table(tmp_path / "on/tables" / name, tmp_path / "off/tables" / name)
    for name in COLUMNS:
        assert _sha(on, name) == _sha(off, name), name

    def stable(steps, arm):
        drop = ("seconds", "io", "path", "append_table")
        text = repr([{k: v for k, v in s.items() if k not in drop} for s in steps])
        return text.replace(repr(str(tmp_path / arm))[1:-1], "<arm>")

    assert stable(r_on["steps"], "on") == stable(r_off["steps"], "off")
    assert any(s["io"].get("cache_reads") for s in r_on["steps"])
    assert not any(s["io"].get("cache_reads") for s in r_off["steps"])


def test_held_flag_writes_reach_the_ms_once_and_every_read_sees_them(src, tmp_path):
    """Issue #79: FLAG writes of cached rows go to the cache only, the MS
    gets them when a read needs the MS itself or the cache closes."""
    ms = shutil.copytree(src, tmp_path / "x.ms")
    field = _fields(ms)
    rows = np.flatnonzero(field == 0)
    with core_ms.open_table(ms) as t:
        flag = t.getcol("FLAG")
    new = ~flag[rows[:4]]
    cols = {"FLAG", "FLAG_ROW"}
    with (
        core_fieldcache.active(ms, rows, field[rows], cols, defer=cols) as c,
        core_profile.profile() as p,
    ):
        with wb.WriteBack(ms, stage="test") as w:
            w.write_flags(int(rows[0]), new)  # rows[:4] are consecutive
        assert p.io["flag_writes_deferred"] == 1
        with core_ms.open_table(ms) as t:
            # the MS itself still has the old flags ...
            raw = t._getcol_rows("FLAG", rows[:4], _raw=True)
            assert np.array_equal(raw, flag[rows[:4]])
            # ... every read sees the new ones: a cached read, then a whole
            # column, which writes the held rows to the MS first
            assert np.array_equal(t.getcol_rows("FLAG", rows[:4]), new)
            whole = t.getcol("FLAG")
        assert np.array_equal(whole[rows[:4]], new)
        assert p.io["flag_flushes"] == 1
        with wb.WriteBack(ms, stage="test") as w:
            w.write_flags(int(rows[0]), flag[rows[:4]])  # held again
        assert c._dirty["FLAG"].any()
    with core_ms.open_table(ms) as t:
        assert np.array_equal(t.getcol("FLAG"), flag)  # written at close
