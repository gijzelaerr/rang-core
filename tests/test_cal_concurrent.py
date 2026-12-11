# SPDX-License-Identifier: MIT
"""Issue #82 (research/results/cal-concurrent/README.md): the calibrate
chain's secondary block runs in a child process beside the polarisation
solves when they are independent, with the same tables, steps and MS bytes
as serially; `core_ms.known_rows` opens a table without its `table.lock`.
Issue #455 (research/results/cal-concurrent-win/README.md): the same on
Windows, and the spawned child never runs the caller's script again."""

import os
import pickle
import shutil
import subprocess
import sys
import types

import numpy as np
import pytest
from rang import cal_chain, core, core_ms, core_ms_write
from rang import core_writeback as wb
from test_c2e_calibrate import calibrator_ms, reference_terms, same_table
from test_field_cache import COLUMNS, _sha

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def _terms(pol_fields=(0,), gsec_fields=(1,), pol_preapply=("K", "G", "B")):
    """K, G, B on field 0; the secondary block (Gsec, Asec, F) on field 1;
    then extendflags and KCROSS, Df on field 0, as `chain_terms` orders
    CARACal's sections."""
    k, g, b, a, f = reference_terms()
    gsec = dict(g, name="Gsec", fields=list(gsec_fields), preapply=["K", "B"],
                interp=["linear", "linear"])  # fmt: skip
    asec = dict(a, name="Asec", fields=list(gsec_fields), tables=["K", "Gsec", "B"],
                gainfield=["0", str(gsec_fields[0]), "0"])  # fmt: skip
    f = dict(f, fields=list(gsec_fields))
    pol = {"solint": "inf", "combine": "", "uvrange": "", "interp": [],
           "model": "unit", "parang": True, "refant": ["m000"],
           "refantmode": "flex", "minsnr": 3.0, "minblperant": 2,
           "preapply": list(pol_preapply)}  # fmt: skip
    kc = dict(pol, type="KCROSS", name="Kcross", fields=list(pol_fields),
              estimator="casa")  # fmt: skip
    df = dict(pol, type="Df", name="Df", fields=list(pol_fields), combine="scan",
              preapply=[*pol_preapply, "Kcross"], clip=0.6, min_data_fraction=None)  # fmt: skip
    ext = {"type": "extend", "name": "extendflags", "fields": list(pol_fields)}
    return [k, g, b, gsec, asec, f, ext, kc, df]


# -- the plan --------------------------------------------------------------------------


class _Cache:  # stands for an open field cache
    pass


def test_the_plan_finds_the_secondary_block():
    terms = _terms()
    plan = cal_chain.concurrent_plan(terms, cache=_Cache())
    assert plan == {"first": 3, "stop": 6, "spawn": 7, "fields": [0]}
    # A polarisation term that pre-applies Gsec leaves Asec and F to the block.
    plan = cal_chain.concurrent_plan(
        _terms(pol_preapply=("K", "Gsec", "B")), cache=_Cache()
    )
    assert plan == {"first": 4, "stop": 6, "spawn": 7, "fields": [0]}


@pytest.mark.parametrize(
    "why",
    [
        "overlap",
        "pol uses F",
        "no cache",
        "solver flags",
        "env off",
        "extend late",
        "solve trace",
    ],
)
def test_the_plan_refuses_what_is_not_independent(why, monkeypatch):
    terms, kw = _terms(), {"cache": _Cache()}
    if why == "overlap":
        terms = _terms(pol_fields=(1,))
    elif why == "pol uses F":  # the last term of the block: nothing left
        terms = _terms(pol_preapply=("K", "F", "B"))
    elif why == "no cache":
        kw["cache"] = None
    elif why == "solver flags":
        kw["sf"] = {"cfg": {}}
    elif why == "env off":
        monkeypatch.setenv("RANG_CAL_CONCURRENT", "0")
    elif why == "solve trace":  # one trace file per solve, one process only
        monkeypatch.setenv("RANG_SOLVE_TRACE", "trace")
    elif why == "extend late":
        terms = [*terms, dict(terms[6], name="extend2")]
    assert cal_chain.concurrent_plan(terms, **kw) is None


def test_a_pooled_executor_keeps_it_serial():
    class Pooled:
        inline = False

    assert (
        cal_chain.concurrent_plan(_terms(), executor=Pooled(), cache=_Cache()) is None
    )


def test_the_variable_is_registered():
    assert "RANG_CAL_CONCURRENT" in {v.name for v in core.ENVIRONMENT}


# -- known row counts --------------------------------------------------------------------


@pytest.fixture(scope="module")
def src(tmp_path_factory):
    pytest.importorskip("astropy")
    from test_c6w_polwire import _with_feed

    return _with_feed(calibrator_ms(tmp_path_factory.mktemp("cc") / "x.ms", seed=82))


def test_known_rows_does_not_read_table_lock(src, tmp_path):
    ms = shutil.copytree(src, tmp_path / "x.ms")
    with core_ms.open_table(ms) as t:
        n, time = t.nrows, t.getcol("TIME")
    with core_ms.open_table(ms / "ANTENNA") as t:
        nant = t.nrows
    assert core.extension().MsTable(str(ms), n).describe()  # the binding
    lock = (ms / "table.lock").read_bytes()
    assert len(lock) > 264
    with core_ms.known_rows(ms):
        # A torn sync record, as a reader could see one mid-write.
        (ms / "table.lock").write_bytes(lock[:264] + bytes(len(lock) - 264))
        with core_ms.open_table(ms) as t:
            assert t.nrows == n and np.array_equal(t.getcol("TIME"), time)
        with core_ms.open_table(ms / "ANTENNA") as t:  # subtables as before
            assert t.nrows == nant
    assert not core_ms._KNOWN_ROWS
    with pytest.raises(OSError):  # without it the record is read
        core_ms.open_table(ms)
    (ms / "table.lock").write_bytes(lock)


# -- the chain ----------------------------------------------------------------------------


def _chain(ms, out, terms, lines):
    return cal_chain.run(
        ms, terms, out_dir=out, weight_column="WEIGHT", log=lines.append
    )


def test_the_chain_is_bit_for_bit_serial_and_concurrent(src, tmp_path, monkeypatch):
    arms = {}
    for arm in ("serial", "concurrent"):
        monkeypatch.setenv("RANG_CAL_CONCURRENT", "0" if arm == "serial" else "1")
        ms = shutil.copytree(src, tmp_path / arm / "x.ms")
        lines = []
        before = wb.flag_writes()
        result = _chain(ms, tmp_path / arm / "tables", _terms(), lines)
        arms[arm] = (ms, result, lines, wb.flag_writes() - before)
    (s_ms, s_res, s_log, s_flags), (c_ms, c_res, c_log, c_flags) = arms.values()
    assert any("in a child process" in line for line in c_log)  # it ran
    assert not any("in a child process" in line for line in s_log)
    assert any(line.startswith("A Asec:") for line in c_log)  # the child's lines
    assert list(s_res["tables"]) == list(c_res["tables"])
    for name in s_res["tables"]:
        same_table(
            tmp_path / "serial/tables" / name, tmp_path / "concurrent/tables" / name
        )
    for name in COLUMNS:
        assert _sha(s_ms, name) == _sha(c_ms, name), name
    for f in sorted(p.name for p in s_ms.iterdir() if p.is_file()):
        if f != "table.lock":
            assert (s_ms / f).read_bytes() == (c_ms / f).read_bytes(), f

    def stable(steps, arm):
        drop = ("seconds", "io", "path", "append_table")
        text = repr([{k: v for k, v in s.items() if k not in drop} for s in steps])
        return text.replace(repr(str(tmp_path / arm))[1:-1], "<arm>")

    assert [s["name"] for s in c_res["steps"]] == [t["name"] for t in _terms()]
    assert stable(s_res["steps"], "serial") == stable(c_res["steps"], "concurrent")
    assert s_flags == c_flags > 0  # the child's FLAG writes are counted here


def test_an_error_in_the_child_fails_the_run(src, tmp_path, monkeypatch):
    monkeypatch.setenv("RANG_CAL_CONCURRENT", "1")
    ms = shutil.copytree(src, tmp_path / "x.ms")
    terms = _terms()
    terms[3] = dict(terms[3], calmode="nonsense")  # Gsec, in the child
    with pytest.raises(Exception, match="nonsense|calmode"):
        _chain(ms, tmp_path / "tables", terms, [])
    assert not core_ms._KNOWN_ROWS


def test_skip_filled_b_is_the_same_serial_and_concurrent(src, tmp_path, monkeypatch):
    """Issue #92 under #82: B (before the block) writes `<B>.filled.json` in
    this process before the child spawns, and KCROSS and Df with
    `skip_filled_b` give the same tables and step records either way."""
    terms = [
        dict(t, skip_filled_b=True) if t["type"] in ("KCROSS", "Df") else t
        for t in _terms()
    ]
    arms = {}
    for arm in ("serial", "concurrent"):
        monkeypatch.setenv("RANG_CAL_CONCURRENT", "0" if arm == "serial" else "1")
        ms = shutil.copytree(src, tmp_path / arm / "x.ms")
        lines = []
        arms[arm] = (ms, _chain(ms, tmp_path / arm / "tables", terms, lines), lines)
    (s_ms, s_res, s_log), (c_ms, c_res, c_log) = arms.values()
    assert any("in a child process" in line for line in c_log)
    assert not any("in a child process" in line for line in s_log)
    for arm, res in (("serial", s_res), ("concurrent", c_res)):
        steps = {s["name"]: s for s in res["steps"]}
        path = tmp_path / arm / "tables" / "B.filled.json"
        assert steps["B"]["filled_mask"] == str(path) and path.is_file()
        assert "filled_mask" not in steps["Gsec"]
        assert set(steps["Kcross"]["skip_filled_b"]) == {"b_tables", "channels"}
        assert steps["Df"]["skip_filled_b"]["b_tables"] == ["B"]
    assert (tmp_path / "serial/tables/B.filled.json").read_bytes() == (
        tmp_path / "concurrent/tables/B.filled.json"
    ).read_bytes()
    assert list(s_res["tables"]) == list(c_res["tables"])
    for name in s_res["tables"]:
        same_table(
            tmp_path / "serial/tables" / name, tmp_path / "concurrent/tables" / name
        )
    for name in COLUMNS:
        assert _sha(s_ms, name) == _sha(c_ms, name), name
    for key in ("Kcross", "Df"):
        s = next(x for x in s_res["steps"] if x["name"] == key)
        c = next(x for x in c_res["steps"] if x["name"] == key)
        assert s["skip_filled_b"] == c["skip_filled_b"]
        assert s["table_sha256"] == c["table_sha256"]


# -- issue #455: Windows, and the spawned child's `__main__` --------------------------


class _Local:  # pickles by reference (this module is importable)
    pass


def test_unshippable_refuses_what_the_child_cannot_import(monkeypatch):
    assert cal_chain._unshippable(("x.ms", _terms(), {"tables": {}}, {})) is None
    assert cal_chain._unshippable({"a": _Local()}) is None

    class Inner:  # a local class: no importable name
        pass

    assert "Inner" in cal_chain._unshippable({"a": Inner()})
    assert cal_chain._unshippable({"log": lambda text: None}) is not None
    # An object of a class defined in the caller's script (its `__main__`).
    main = types.ModuleType("__main__")
    main.Mine = type("Mine", (), {"__module__": "__main__"})
    monkeypatch.setitem(sys.modules, "__main__", main)
    assert "Mine" in cal_chain._unshippable({"a": main.Mine()})
    assert sys.modules["__main__"] is main  # restored


def test_unshippable_arguments_run_the_block_here(src, tmp_path, monkeypatch):
    """When the child's arguments cannot be sent, the block runs in this
    process, in term order, with a log line that says why."""
    monkeypatch.setattr(cal_chain, "_unshippable", lambda payload: "test reason")
    arms = {}
    for arm in ("serial", "fallback"):
        monkeypatch.setenv("RANG_CAL_CONCURRENT", "0" if arm == "serial" else "1")
        ms = shutil.copytree(src, tmp_path / arm / "x.ms")
        lines = []
        arms[arm] = (ms, _chain(ms, tmp_path / arm / "tables", _terms(), lines), lines)
    (s_ms, s_res, _), (f_ms, f_res, f_log) = arms.values()
    assert any(
        "Gsec, Asec, F: run here, not in a child process" in line
        and "test reason" in line
        for line in f_log
    )
    assert not any("in a child process beside" in line for line in f_log)
    assert [s["name"] for s in f_res["steps"]] == [t["name"] for t in _terms()]
    for name in s_res["tables"]:
        same_table(
            tmp_path / "serial/tables" / name, tmp_path / "fallback/tables" / name
        )
    for name in COLUMNS:
        assert _sha(s_ms, name) == _sha(f_ms, name), name


UNGUARDED = """# Calls cal_chain.run at module level, with no `if __name__ == "__main__":`.
import os, pathlib, pickle, sys

ms, out, terms, marks = sys.argv[1:5]
with open(marks, "a") as f:
    f.write(f"{os.getpid()}\\n")
from rang import cal_chain

terms = pickle.loads(pathlib.Path(terms).read_bytes())
cal_chain.run(ms, terms, out_dir=out, weight_column="WEIGHT", log=print)
print("unguarded: done")
"""


@pytest.mark.parametrize("launch", ["script", "module"])
def test_an_unguarded_script_runs_once(src, tmp_path, launch):
    """Issue #455: spawn would run an unguarded caller's script (or its `-m`
    module) again in the child, repeating its work beside this process;
    `_bare_main` keeps it from doing so. The module body runs once, and the
    child path ran."""
    ms = shutil.copytree(src, tmp_path / "x.ms")
    (tmp_path / "terms.pkl").write_bytes(pickle.dumps(_terms()))
    (tmp_path / "unguarded_cal.py").write_text(UNGUARDED, encoding="utf-8")
    marks = tmp_path / "marks.txt"
    head = (
        [sys.executable, str(tmp_path / "unguarded_cal.py")]
        if launch == "script"
        else [sys.executable, "-m", "unguarded_cal"]
    )
    env = {**os.environ, "RANG_CAL_CONCURRENT": "1"}
    env.pop("RANG_SOLVE_TRACE", None)
    run = subprocess.run(
        [*head, str(ms), str(tmp_path / "tables"), str(tmp_path / "terms.pkl"),
         str(marks)],
        check=False, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=600,
    )  # fmt: skip
    assert run.returncode == 0, run.stdout + run.stderr
    assert "in a child process beside" in run.stdout
    assert "unguarded: done" in run.stdout
    assert len(marks.read_text().split()) == 1, run.stdout + run.stderr
