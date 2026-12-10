# SPDX-License-Identifier: MIT
"""Issue #82 (research/results/cal-concurrent/README.md): the calibrate
chain's secondary block runs in a child process beside the polarisation
solves when they are independent, with the same tables, steps and MS bytes
as serially; `core_ms.known_rows` opens a table without its `table.lock`."""

import os
import shutil

import numpy as np
import pytest
from rang import cal_chain, core, core_chunks, core_ms, core_ms_write
from rang import core_writeback as wb
from test_c2e_calibrate import calibrator_ms, reference_terms, same_table
from test_field_cache import COLUMNS, _sha

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
posix = pytest.mark.skipif(os.name == "nt", reason="serial on Windows (cal_chain)")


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


@posix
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
    names = {v.name for v in core.ENVIRONMENT}
    assert {"RANG_CAL_CONCURRENT", "RANG_CAL_CONCURRENT_SPLIT"} <= names


# -- the split (issue #456) -----------------------------------------------------------


def test_the_split_mode(monkeypatch):
    monkeypatch.delenv("RANG_CAL_CONCURRENT_SPLIT", raising=False)
    assert cal_chain.split_mode() == "cost"
    for value, want in (("half", "half"), (" Cost ", "cost"), ("0.25", 0.25)):
        monkeypatch.setenv("RANG_CAL_CONCURRENT_SPLIT", value)
        assert cal_chain.split_mode() == want
    for bad in ("1", "0", "third", "-0.5"):
        monkeypatch.setenv("RANG_CAL_CONCURRENT_SPLIT", bad)
        with pytest.raises(ValueError, match="RANG_CAL_CONCURRENT_SPLIT"):
            cal_chain.split_mode()


def test_the_split_shares_threads_and_memory():
    terms = _terms()
    block, tail = terms[3:6], terms[7:]  # Gsec, Asec, F on 1; Kcross, Df on 0
    rows = {0: 1000, 1: 500}
    split = cal_chain.concurrent_split
    half = split(block, tail, 8, None, rows, "half")
    assert half == {"mode": "half", "share": 0.5, "threads": (4, 4),
                    "budget": (None, None)}  # fmt: skip
    c = cal_chain.TERM_COST
    mine = (c["G"] + c["A"] + c["F"]) * 500
    want = mine / (mine + (c["KCROSS"] + c["Df"]) * 1000)
    cost = split(block, tail, 8, None, rows, "cost")
    assert cost["share"] == pytest.approx(want)
    assert cost["threads"] == (8 - round(8 * want), round(8 * want))
    # Each side keeps at least one thread; one thread is not shared.
    assert split(block, tail, 8, None, rows, 0.99)["threads"] == (1, 7)
    assert split(block, tail, 8, None, rows, 0.01)["threads"] == (7, 1)
    assert split(block, tail, 3, None, rows, "half")["threads"] in ((1, 2), (2, 1))
    assert "nothing to share" in split(block, tail, 1, None, rows, "half")
    # The memory limit: the two shares add up to it.
    budget = core_chunks.Budget(8.0, 1500, (16, 4))
    parent, child = split(block, tail, 8, budget, rows, 0.3)["budget"]
    assert parent.share == pytest.approx(0.7) and child.share == pytest.approx(0.3)
    total = parent.limit_bytes + child.limit_bytes
    assert budget.limit_bytes - 2 <= total <= budget.limit_bytes
    assert "share beside" in child.limit_text
    assert budget.limit_text == "8"  # the stage's own budget is unchanged
    # A share below what a process needs: serial instead of a failed run.
    tight = core_chunks.Budget(1.0, 1500, (16, 4))
    assert "memory share" in split(block, tail, 8, tight, rows, "half")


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


def _chain(ms, out, terms, lines, budget=None):
    return cal_chain.run(
        ms,
        terms,
        out_dir=out,
        weight_column="WEIGHT",
        log=lines.append,
        budget=budget,
        chunk_rows=None if budget is None else budget.rows("apply"),
    )


@pytest.fixture
def four_threads():
    """The calibration kernels of this process capped at 4 threads, so that
    the chain has threads to share whatever pool the test runner has."""
    core.extension().kernel_threads(4)
    yield
    core.extension().kernel_threads(0)


def _binding_budget(ms, share):
    """A `core_chunks.Budget` whose shares (`share` and 1 - share) leave
    about 1 MiB for chunks: the solves and apply chunks are cut small there,
    and the serial run plans under the whole limit."""
    with core_ms.open_table(ms) as t:
        nrows, cell = t.nrows, t.getcol("DATA", 0, 1).shape[1:]
    fixed = core_chunks.BASE_BYTES + core_chunks.ROW_BYTES * nrows + (1 << 20)
    limit = fixed / min(share, 1.0 - share) / core_chunks.GIB
    return core_chunks.Budget(limit, nrows, tuple(cell))


@posix
@pytest.mark.parametrize("split", ["half", "0.01", "0.99"])
def test_the_chain_is_bit_for_bit_serial_and_concurrent(
    src, tmp_path, monkeypatch, four_threads, split
):
    # half: 2 threads each, and memory shares that cut the chunks; 0.01 and
    # 0.99: one thread in the child or in this process (issue #456).
    monkeypatch.setenv("RANG_CAL_CONCURRENT_SPLIT", split)
    budget = _binding_budget(src, 0.5) if split == "half" else None
    arms = {}
    for arm in ("serial", "concurrent"):
        monkeypatch.setenv("RANG_CAL_CONCURRENT", "0" if arm == "serial" else "1")
        ms = shutil.copytree(src, tmp_path / arm / "x.ms")
        lines = []
        before = wb.flag_writes()
        result = _chain(ms, tmp_path / arm / "tables", _terms(), lines, budget)
        arms[arm] = (ms, result, lines, wb.flag_writes() - before)
    (s_ms, s_res, s_log, s_flags), (c_ms, c_res, c_log, c_flags) = arms.values()
    want = {"half": "threads 2 here and 2 there", "0.01": "threads 3 here and 1 there",
            "0.99": "threads 1 here and 3 there"}[split]  # fmt: skip
    assert any("in a child process" in line and want in line for line in c_log), c_log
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


@posix
def test_one_thread_runs_serially(src, tmp_path, monkeypatch):
    monkeypatch.setenv("RANG_CAL_CONCURRENT", "1")
    ms = shutil.copytree(src, tmp_path / "x.ms")
    core.extension().kernel_threads(1)
    try:
        lines = []
        _chain(ms, tmp_path / "tables", _terms(), lines)
    finally:
        core.extension().kernel_threads(0)
    assert not any("in a child process" in line for line in lines)
    assert any("run here (1 thread: nothing to share" in line for line in lines)


@posix
def test_an_error_in_the_child_fails_the_run(src, tmp_path, monkeypatch):
    monkeypatch.setenv("RANG_CAL_CONCURRENT", "1")
    ms = shutil.copytree(src, tmp_path / "x.ms")
    terms = _terms()
    terms[3] = dict(terms[3], calmode="nonsense")  # Gsec, in the child
    with pytest.raises(Exception, match="nonsense|calmode"):
        _chain(ms, tmp_path / "tables", terms, [])
    assert not core_ms._KNOWN_ROWS
